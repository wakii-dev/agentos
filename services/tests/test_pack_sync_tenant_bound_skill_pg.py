"""Spec hr-07-fptshop T-1 / R-4 — one logical skill, a different definition per tenant.

Two library packs ship the SAME ``skill_id`` with DISJOINT ``deployment.tenants``; one
HO-shared worker pack (both tenants) references that ``skill_id``. Through the one sync
path (``pack_sync.run`` → ``loader.seed_worker_pack``), each tenant must end up with ITS
pack's definition, and the worker must install in both tenants.

Real PostgreSQL clone; synthetic packs from ``_dwf_lib_support`` (no use-case data).
Red when the binding breaks: a second pack overwriting the first tenant's row, a sync
refusing a ``skill_id`` shipped twice, or the worker waiting on a tenant it never gets.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from services.runtime.workforce_seed import pack_sync
from services.runtime.workforce_seed.skill_library import library_row_id
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    LIB_SKILL, MAINTAINER, OTHER_TENANT, TENANT, fetch, library_pack, store, worker_pack_v2,
)
from services.tests.test_pack_sync_run_pg import fake_trial

LIB_A, LIB_B, WORKER = "library-demo-a", "library-demo-b", "dwf-lib-demo"


def _library(pack_id: str, tenant: str, mission: str) -> dict:
    pack = library_pack(tenants=(tenant,))
    pack["pack_id"] = pack_id
    pack["skills"] = [e for e in pack["skills"] if e["skill_id"] == LIB_SKILL]
    pack["skills"][0]["spec"]["mission"] = mission
    return pack


def _env(tmp_path: Path) -> dict:
    packs = tmp_path / "packs"
    packs.mkdir()
    worker = worker_pack_v2(second=False)
    worker["deployment"] = {"kind": "ho_shared", "tenants": [TENANT, OTHER_TENANT]}
    # The write step needs a library the test does not ship per tenant; keep the read only.
    steps = worker["workflows"][0]["definition"]["steps"]
    worker["workflows"][0]["definition"]["steps"] = [steps[0]]
    docs = [_library(LIB_A, TENANT, "Bản của tenant A."),
            _library(LIB_B, OTHER_TENANT, "Bản của tenant B."), worker]
    for doc in docs:
        (packs / f"{doc['pack_id']}.json").write_text(json.dumps(doc, ensure_ascii=False),
                                                     encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"libraries": [LIB_A, LIB_B], "workers": [WORKER],
                                    "excluded": []}), encoding="utf-8")
    return {"packs": packs, "manifest": manifest}


def _mission(store, tenant: str) -> str:
    [row] = fetch(store, "SELECT v.spec_json FROM skills s JOIN skill_versions v "
                         "ON v.id = s.current_version_id WHERE s.id=%s AND s.tenant_id=%s",
                  (library_row_id(LIB_SKILL, tenant), tenant))
    spec = row["spec_json"]
    return (json.loads(spec) if isinstance(spec, str) else spec)["mission"]


def test_same_skill_id_in_two_libraries_binds_per_tenant(store, tmp_path):
    env = _env(tmp_path)
    results = pack_sync.run(store, mode="auto", maintainer_sub=MAINTAINER,
                            manifest_path=env["manifest"], pack_dir=env["packs"],
                            trial=fake_trial)
    status = {r["pack_id"]: (r["status"], r.get("detail")) for r in results}
    assert {p: s for p, (s, _) in status.items()} == {
        LIB_A: "synced", LIB_B: "synced", WORKER: "synced"}, status
    assert _mission(store, TENANT) == "Bản của tenant A."
    assert _mission(store, OTHER_TENANT) == "Bản của tenant B."
    tenants = {r["tenant_id"] for r in fetch(
        store, "SELECT tenant_id FROM workflows WHERE id LIKE %s", ("wf_dwf_lib_main.%",))}
    assert tenants == {TENANT, OTHER_TENANT}


def test_a_second_pass_keeps_each_tenant_definition(store, tmp_path):
    env = _env(tmp_path)
    kw = {"mode": "auto", "maintainer_sub": MAINTAINER, "manifest_path": env["manifest"],
          "pack_dir": env["packs"], "trial": fake_trial}
    pack_sync.run(store, **kw)
    again = {r["pack_id"]: r["status"] for r in pack_sync.run(store, **copy.deepcopy(kw))}
    assert again == {LIB_A: "skipped", LIB_B: "skipped", WORKER: "skipped"}
    assert _mission(store, TENANT) == "Bản của tenant A."
    assert _mission(store, OTHER_TENANT) == "Bản của tenant B."
