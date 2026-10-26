"""Factory R-14 — one HO-shared worker pack, one instance per tenant (orchestrator OQ-1).

Ids are ``<pack id>.<tenant>`` (workers / workflows are global PKs); the canonical
identity stays as metadata; a re-run is a no-op; tenants never see each other's
rows — through the tenant filter for workflows/workers (no RLS policy exists on
those tables) and through the REAL ``app.tenant`` policy on ``intent_example``.
Real PostgreSQL.
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    EXAMPLES, OTHER_TENANT, TENANT, fetch, install_library, store, worker_pack_v2,
)

TENANTS = (TENANT, OTHER_TENANT)
READER_ROLE = "dwf_lib_rls_reader"


def shared_pack() -> dict:
    pack = worker_pack_v2()
    pack.pop("tenant_id")
    pack["deployment"] = {"kind": "ho_shared", "tenants": list(TENANTS)}
    # a chip that hands over to the pack's OTHER workflow (must follow the instance)
    pack["workflows"][0]["definition"]["next_steps"][0]["target"] = "workflow:wf_dwf_lib_second"
    return pack


@pytest.fixture
def shared(store):
    install_library(store, tenants=TENANTS)
    return store


def test_one_call_installs_one_instance_per_tenant(shared):
    summary = seed_worker_pack(shared, shared_pack())
    assert [i["tenant_id"] for i in summary["instances"]] == list(TENANTS)
    for inst in summary["instances"]:
        t = inst["tenant_id"]
        assert inst["worker_id"] == f"wk_dwf_lib_demo.{t}"
        assert inst["workflow_ids"] == [f"wf_dwf_lib_main.{t}", f"wf_dwf_lib_second.{t}"]
        assert inst["published"] == inst["workflow_ids"]
    rows = fetch(shared, "SELECT w.id, w.tenant_id, w.status, w.definition_json->'_pack_ref' "
                         "AS ref, k.tenant_id AS worker_tenant, k.config_json->'pack_ref' AS wref "
                         "FROM workflows w JOIN workers k ON k.worker_id = w.worker_id "
                         "WHERE w.id LIKE 'wf_dwf_lib_main.%%' ORDER BY w.tenant_id")
    assert [(r["id"], r["tenant_id"], r["worker_tenant"]) for r in rows] == [
        (f"wf_dwf_lib_main.{TENANT}", TENANT, TENANT),
        (f"wf_dwf_lib_main.{OTHER_TENANT}", OTHER_TENANT, OTHER_TENANT)]
    assert {r["ref"]["workflow_id"] for r in rows} == {"wf_dwf_lib_main"}
    assert {r["wref"]["worker_id"] for r in rows} == {"wk_dwf_lib_demo"}
    # one definition, N instances: the canonical metadata is identical, the label
    # targets point at the tenant's own instance
    assert all(r["ref"] == {"pack_id": "dwf-lib-demo", "workflow_id": "wf_dwf_lib_main"}
               for r in rows)
    chips = fetch(shared, "SELECT tenant_id, definition_json->'next_steps'->0->>'target' AS t "
                          "FROM workflows WHERE id LIKE 'wf_dwf_lib_main.%%'")
    assert {(c["tenant_id"], c["t"]) for c in chips} == {
        (t, f"workflow:wf_dwf_lib_second.{t}") for t in TENANTS}


def test_a_rerun_gives_the_same_ids_and_no_duplicates(shared):
    first = seed_worker_pack(shared, shared_pack())
    second = seed_worker_pack(shared, shared_pack())
    assert first == second
    assert fetch(shared, "SELECT COUNT(*) AS n FROM workflows WHERE id LIKE 'wf_dwf_lib_%%'"
                 )[0]["n"] == 4
    assert fetch(shared, "SELECT COUNT(*) AS n FROM workflow_versions "
                         "WHERE workflow_id LIKE 'wf_dwf_lib_%%'")[0]["n"] == 4
    assert fetch(shared, "SELECT COUNT(*) AS n FROM workers "
                         "WHERE worker_id LIKE 'wk_dwf_lib_demo%%'")[0]["n"] == 2


def test_a_single_tenant_pack_keeps_its_ids(shared):
    summary = seed_worker_pack(shared, worker_pack_v2(), tenant_id=TENANT)
    assert summary["worker_id"] == "wk_dwf_lib_demo"
    assert summary["workflow_ids"] == ["wf_dwf_lib_main", "wf_dwf_lib_second"]


def test_a_narrowed_run_installs_the_same_instance(shared):
    one = seed_worker_pack(shared, shared_pack(), tenant_id=OTHER_TENANT)
    assert [i["worker_id"] for i in one["instances"]] == [f"wk_dwf_lib_demo.{OTHER_TENANT}"]
    with pytest.raises(PackValidationError, match="not in this ho_shared"):
        seed_worker_pack(shared, shared_pack(), tenant_id="frt")


def test_each_tenant_sees_only_its_own_instance(shared):
    seed_worker_pack(shared, shared_pack())
    for tenant in TENANTS:
        other = OTHER_TENANT if tenant == TENANT else TENANT
        ids = {r["id"] for r in fetch(shared, "SELECT id FROM workflows WHERE tenant_id=%s",
                                      (tenant,))}
        assert f"wf_dwf_lib_main.{tenant}" in ids and f"wf_dwf_lib_main.{other}" not in ids
        servers = fetch(shared, "SELECT COUNT(*) AS n FROM mcp_servers WHERE tenant_id=%s",
                        (tenant,))
        assert servers[0]["n"] == 2


def test_rls_on_the_intent_corpus_isolates_the_instances(shared, pg_conn):
    """The ``intent_example_tenant`` policy, exercised by a NON-owner role (the
    owner bypasses ENABLE-without-FORCE RLS, TD-0437)."""
    seed_worker_pack(shared, shared_pack())
    with pg_conn.cursor() as cur:
        cur.execute(f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{READER_ROLE}') THEN
                CREATE ROLE {READER_ROLE} NOLOGIN; END IF; END $$""")
        cur.execute(f"GRANT SELECT ON intent_example TO {READER_ROLE}")
    pg_conn.commit()
    seen = {}
    for tenant in TENANTS:
        with pg_conn.cursor() as cur:
            cur.execute(f"SET LOCAL ROLE {READER_ROLE}")
            cur.execute("SELECT set_config('app.tenant', %s, true)", (tenant,))
            cur.execute("SELECT DISTINCT tenant_id, label FROM intent_example "
                        "WHERE source_ref = 'pack:dwf-lib-demo'")
            seen[tenant] = {(r["tenant_id"], r["label"]) for r in cur.fetchall()}
        pg_conn.rollback()
    for tenant in TENANTS:
        assert seen[tenant] == {(tenant, f"workflow:wf_dwf_lib_main.{tenant}")}
    texts = fetch(shared, "SELECT text FROM intent_example WHERE label=%s",
                  (f"workflow:wf_dwf_lib_main.{TENANT}",))
    assert sorted({r["text"] for r in texts} & set(EXAMPLES)) == sorted(EXAMPLES)
