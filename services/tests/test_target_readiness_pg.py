"""#2559 slice 1 — ``target_readiness`` on REAL ``workflows`` rows (PG only, ``pg_store``).

The op runs through ``execute_skill_spec_step`` (the one path of the Temporal activity and the dev
executor), reads the rows with the hand-off's own SQL (``find_target`` + ``tenant_instance``) and
agrees with ``assert_target_runnable`` on every row: published in the tenant, archived, tested,
published only in the OTHER tenant, absent, and an HO-shared ``<id>.<tenant>`` instance named by its
canonical id.
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.triggers.targets import (
    CAUSE_OF_CODE, SpawnRefused, assert_target_runnable, load_target)

TENANT, OTHER, WORKER = "tnt_a", "tnt_b", "wk_rdy"


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'','sub-o')", (WORKER, TENANT))
    return pg_store


def _wf(store, wid, *, status="published", tenant=TENANT, canonical=None) -> None:
    definition = {"steps": [{"id": "s1", "type": "noop"}]}
    if canonical:
        definition["_pack_ref"] = {"pack_id": "p", "workflow_id": canonical}
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "created_by, definition_json) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)",
                    (wid, tenant, wid, status, WORKER, "sub-o", json.dumps(definition)))


SPEC = {
    "skill_id": "rdy", "name": "rdy", "skill_type": "transform", "mission": "readiness",
    "inputs": [{"name": "rows", "type": "table", "source": "skill", "required": True},
               {"name": "reference", "type": "table", "source": "skill", "required": True}],
    "outputs": [{"name": "rows_mapped", "type": "table"}],
    "operations": [
        {"id": "lookup", "kind": "merge", "input_ref": ["rows", "reference"],
         "params": {"mode": "join", "join_how": "left", "left_on": ["use_case"],
                    "right_on": ["use_case"], "mark_unmatched": True}},
        {"id": "ready", "kind": "target_readiness", "input_ref": ["lookup", "rows"],
         "params": {"workflow_column": "workflow_id"}}],
    "acceptance_criteria": [{"id": "n", "kind": "row_count", "expect": "one row per input row"}],
    "version": 1,
}
CASES = [("pub", "wf_pub"), ("arch", "wf_arch"), ("test", "wf_test"), ("far", "wf_far"),
         ("absent", "wf_absent"), ("shared", "wf_shared")]
WANT = {"pub": "", "arch": "not_published", "test": "not_published", "far": "not_found",
        "absent": "not_found", "shared": ""}


def _step(store, tenant=TENANT) -> pd.DataFrame:
    from services.runtime.specs.run_skill_spec_exec import execute_skill_spec_step

    rows = pd.DataFrame({"use_case": [c for c, _ in CASES], "ticket": [f"K-{i}" for i in range(6)]})
    reference = pd.DataFrame({"use_case": [c for c, _ in CASES],
                              "workflow_id": [w for _, w in CASES],
                              "title": [f"T {c}" for c, _ in CASES]})
    out = asyncio.run(execute_skill_spec_step(
        SPEC, {"rows": rows, "reference": reference}, run_id="run_rdy", step_id="s", store=store,
        tenant_id=tenant, persist=False))
    return out["rows_mapped"]


def _seed(store) -> None:
    _wf(store, "wf_pub")
    _wf(store, "wf_arch", status="archived")
    _wf(store, "wf_test", status="tested")
    _wf(store, "wf_far", tenant=OTHER)                         # published, but in the OTHER tenant
    _wf(store, f"wf_shared.{TENANT}", canonical="wf_shared")   # HO-shared instance of the tenant
    _wf(store, f"wf_shared.{OTHER}", tenant=OTHER, status="archived", canonical="wf_shared")


def test_real_rows_every_state(store):
    _seed(store)
    out = _step(store)
    got = dict(zip(out["use_case"], out["target_cause"]))
    assert got == WANT
    unready = dict(zip(out["use_case"], out["target_unready_id"]))
    assert unready == {c: ("" if WANT[c] == "" else w) for c, w in CASES}
    for case in ("arch", "test", "far", "absent"):
        row = out[out["use_case"] == case].iloc[0]
        assert row["workflow_id"] is None and row["title"] is None
        assert row["_join_status"] == "left_only" and row["ticket"].startswith("K-")
    ok = out[out["use_case"] == "pub"].iloc[0]
    assert ok["workflow_id"] == "wf_pub" and ok["_join_status"] == "both"


def test_the_other_tenants_row_never_makes_this_tenant_ready(store):
    _seed(store)
    out = _step(store, tenant=OTHER)
    got = dict(zip(out["use_case"], out["target_cause"]))
    assert got["far"] == ""                       # published in tnt_b: ready THERE
    assert got["pub"] == "not_found"              # tnt_a's row is not tnt_b's
    assert got["shared"] == "not_published"       # tnt_b's own (archived) instance, not tnt_a's


def test_the_op_agrees_with_the_gate_on_every_real_row(store):
    _seed(store)
    out = _step(store)
    for case, wid in CASES:
        want = dict(zip(out["use_case"], out["target_cause"]))[case]
        from services.runtime.triggers.targets import tenant_instance

        try:
            target = load_target(store, tenant_instance(store, wid, TENANT))
            assert_target_runnable(store, target, tenant_id=TENANT, subject_sub="")
            code = None
        except SpawnRefused as exc:
            code = None if "đứng tên" in str(exc) else exc.code
        assert want == ("" if code is None else CAUSE_OF_CODE[code]), case


def test_an_unreadable_store_fails_loud(store):
    from services.runtime.operations.base import OperationError

    _seed(store)

    class Down:
        def _conn(self):
            raise RuntimeError("db down")

    with pytest.raises(OperationError):
        _step(Down())


def test_a_same_id_row_of_another_tenant_is_never_this_tenants_instance(store):
    """The tenant filter of ``tenant_instance``' SQL (FakeStore re-implements it, so only real
    rows can pin it): ``wf_x.tnt_a`` exists but belongs to tnt_b, and is published there."""
    from services.runtime.triggers.targets import tenant_instance

    _wf(store, f"wf_x.{TENANT}", tenant=OTHER, canonical="wf_x")
    _wf(store, "wf_x", tenant=OTHER)
    assert tenant_instance(store, "wf_x", TENANT) == "wf_x"   # NOT the other tenant's row
    from services.runtime.operations.target_readiness import execute
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    lookup = pd.DataFrame({"use_case": ["X"], "workflow_id": ["wf_x"]})
    out = asyncio.run(execute({"workflow_column": "workflow_id"}, [lookup, lookup[["use_case"]]],
                              OpContext(expr=ExprEngine(),
                                        extra={"store": store, "tenant_id": TENANT})))
    assert out["target_cause"].tolist() == ["not_found"]
    assert out["workflow_id"].tolist() == [None]
