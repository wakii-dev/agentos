"""A worker pack places its worker in an org unit: ``worker.org_unit`` (a slug).

Spec hr-bhxh-worker-consolidation R-7 (T-2). The seed loader resolves the slug per
tenant to ``workers.org_unit_id`` (``writers._seed_worker``):

* a slug the tenant has ⇒ that tenant's ``org_units.id``;
* a slug the tenant lacks (or a malformed one) ⇒ ``PackValidationError`` and NOTHING of
  the pack is written (one transaction);
* a unit already on the row (Portal re-assign) is kept on re-install;
* a pack that declares no unit keeps the old behaviour (row value untouched);
* a shared (``ho_shared``) pack resolves the slug in EACH tenant (different ids);
* a row that moves tenant never keeps the other tenant's unit.

Real PG (``pg_store``), synthetic org units + a synthetic pack — no use case.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workforce_seed import PackValidationError, seed_worker_pack

ROOT = Path(__file__).resolve().parents[2]
TENANTS = ("fptshop", "long_chau")
SLUG = "sample-operations"
#: ``{tenant: {slug: id}}`` of the synthetic units each test seeds.
UNITS = {
    "fptshop": {SLUG: "ou_test_fpt_ops", "sample-finance": "ou_test_fpt_fin"},
    "long_chau": {SLUG: "ou_test_lc_ops", "sample-finance": "ou_test_lc_fin"},
}
WORKER = "wk_sample_org_unit"


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as conn:
        apply_to(conn)
        for tenant, units in UNITS.items():
            for slug, unit_id in units.items():
                pg_store._exec(
                    conn, "INSERT INTO org_units (id, tenant_id, slug, name, kind) "
                          "VALUES (?,?,?,?,'department')",
                    (unit_id, tenant, slug, f"Phòng mẫu {slug}"))
        conn.commit()
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_store


def _pack(org_unit: str | None = SLUG, *, shared: bool = False) -> dict:
    worker = {"worker_id": WORKER, "display_name": "An Thử Phòng",
              "owner_role": "finance.lead", "visibility": "tenant", "delegation_level": 1}
    if org_unit is not None:
        worker["org_unit"] = org_unit
    pack = {
        "pack_id": "sample-org-unit", "pack_version": "1.0.0", "tenant_id": "fptshop",
        "worker": worker, "mcp_servers": [],
        "workflow": {
            "id": "wf_sample_org_unit", "name": "Quy trình mẫu", "domain": "demo",
            "version": "1.0.0", "visibility": "tenant", "status": "tested",
            "definition": {"inputs": [], "steps": [
                {"id": "only", "type": "noop", "depends_on": []}], "next_steps": []},
        },
    }
    if shared:
        pack["deployment"] = {"kind": "ho_shared", "tenants": list(TENANTS)}
    return pack


def _row(store, worker_id: str = WORKER) -> dict | None:
    with store._conn() as conn:
        return store._fetchone(
            conn, "SELECT tenant_id, org_unit_id FROM workers WHERE worker_id = ?",
            (worker_id,))


def _set_unit(store, unit_id: str | None, worker_id: str = WORKER) -> None:
    """What the Portal admin re-assign writes (``routes_workers`` PATCH)."""
    with store._conn() as conn:
        store._exec(conn, "UPDATE workers SET org_unit_id = ? WHERE worker_id = ?",
                    (unit_id, worker_id))
        conn.commit()


def _count(store, sql: str, params: tuple) -> int:
    with store._conn() as conn:
        return int(store._fetchone(conn, f"SELECT COUNT(*) AS n {sql}", params)["n"])


# ── resolution ──────────────────────────────────────────────────────────────


def test_slug_resolves_to_the_tenant_unit(store):
    seed_worker_pack(store, _pack(), tenant_id="fptshop")
    assert _row(store) == {"tenant_id": "fptshop", "org_unit_id": UNITS["fptshop"][SLUG]}


@pytest.mark.parametrize("slug", ["no-such-unit", "Phong HR", "sample_operations"])
def test_unknown_or_malformed_slug_refuses_the_pack_and_writes_nothing(store, slug):
    with pytest.raises(PackValidationError, match="org_unit") as err:
        seed_worker_pack(store, _pack(slug), tenant_id="fptshop")
    assert slug in str(err.value)
    if slug == "no-such-unit":  # the error names the tenant the slug was looked up in
        assert "fptshop" in str(err.value)
    assert _row(store) is None
    assert _count(store, "FROM workflows WHERE id = ?", ("wf_sample_org_unit",)) == 0


def test_a_slug_of_another_tenant_only_is_refused(store):
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO org_units (id, tenant_id, slug, name, kind) "
                          "VALUES ('ou_test_lc_only', 'long_chau', 'lc-only-unit', "
                          "'Phòng chỉ LC', 'department')")
        conn.commit()
    with pytest.raises(PackValidationError, match="'lc-only-unit'.*'fptshop'"):
        seed_worker_pack(store, _pack("lc-only-unit"), tenant_id="fptshop")
    assert _row(store) is None


# ── what a re-install keeps ─────────────────────────────────────────────────


def test_portal_assignment_survives_a_reinstall(store):
    seed_worker_pack(store, _pack(), tenant_id="fptshop")
    _set_unit(store, UNITS["fptshop"]["sample-finance"])
    seed_worker_pack(store, _pack(), tenant_id="fptshop")
    assert _row(store)["org_unit_id"] == UNITS["fptshop"]["sample-finance"]


def test_an_unplaced_row_takes_the_pack_unit(store):
    seed_worker_pack(store, _pack(None), tenant_id="fptshop")
    assert _row(store)["org_unit_id"] is None
    seed_worker_pack(store, _pack(), tenant_id="fptshop")
    assert _row(store)["org_unit_id"] == UNITS["fptshop"][SLUG]


def test_a_pack_without_org_unit_leaves_the_row_untouched(store):
    seed_worker_pack(store, _pack(None), tenant_id="fptshop")
    _set_unit(store, UNITS["fptshop"]["sample-finance"])
    seed_worker_pack(store, _pack(None), tenant_id="fptshop")
    assert _row(store)["org_unit_id"] == UNITS["fptshop"]["sample-finance"]


def test_reinstall_is_idempotent(store):
    first = seed_worker_pack(store, _pack(), tenant_id="fptshop")
    assert seed_worker_pack(store, _pack(), tenant_id="fptshop") == first
    assert _row(store)["org_unit_id"] == UNITS["fptshop"][SLUG]


# ── tenancy ─────────────────────────────────────────────────────────────────


def test_shared_pack_resolves_the_slug_in_each_tenant(store):
    seed_worker_pack(store, _pack(shared=True))
    rows = {t: _row(store, f"{WORKER}.{t}") for t in TENANTS}
    assert rows == {t: {"tenant_id": t, "org_unit_id": UNITS[t][SLUG]} for t in TENANTS}
    assert rows["fptshop"]["org_unit_id"] != rows["long_chau"]["org_unit_id"]


def test_shared_pack_with_a_slug_missing_in_one_tenant_fails_loud(store):
    with store._conn() as conn:
        store._exec(conn, "DELETE FROM org_units WHERE id = ?", (UNITS["long_chau"][SLUG],))
        conn.commit()
    with pytest.raises(PackValidationError, match="'long_chau'"):
        seed_worker_pack(store, _pack(shared=True))
    assert _row(store, f"{WORKER}.long_chau") is None


def test_a_row_moving_tenant_never_keeps_the_other_tenant_unit(store):
    seed_worker_pack(store, _pack(), tenant_id="fptshop")
    seed_worker_pack(store, copy.deepcopy(_pack()), tenant_id="long_chau")
    assert _row(store) == {"tenant_id": "long_chau", "org_unit_id": UNITS["long_chau"][SLUG]}


# ── the pack contract ───────────────────────────────────────────────────────


def test_the_pack_schema_accepts_a_slug_and_refuses_anything_else():
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    docs = [json.loads((ROOT / "contracts/schemas" / name).read_text("utf-8"))
            for name in ("worker-pack.schema.json", "skill-spec.schema.json")]
    registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs)
    validator = Draft202012Validator(docs[0], registry=registry)
    assert not list(validator.iter_errors(_pack()))
    for bad in ("Phòng HR", "sample_operations", ""):
        assert list(validator.iter_errors(_pack(bad))), bad
