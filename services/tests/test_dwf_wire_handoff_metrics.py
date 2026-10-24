"""stage-0c-wire items 3 + 4 — handoff compile at both compile points; run-end metric.

* a ``workflow_call`` op becomes a ``handoff`` step at the loader (2-workflow pack, also
  shared: the target is re-pointed at the tenant instance) and at
  ``spec_workflow.build_workflow_definition``;
* ``agentos_factory_runs_total`` counts the run END once, on the transition to a
  terminal status, labelled with the door that started it;
* the ``workflow.py`` extraction is a pure move (names re-exported, same objects).
Real PostgreSQL for the pack + run rows.
"""
from __future__ import annotations

import asyncio
import copy

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    TENANT, rows, store, temporal, wire_pack,
)

A, B = "wf_dwf_wire", "wf_dwf_wire_b"


def handoff_skill(target: str = B) -> dict:
    return {"skill_id": "sk_wire_handoff", "name": "Chuyển giao", "skill_type": "action",
            "mission": "Chuyển việc sang quy trình xử lý.",
            "inputs": [], "outputs": [{"name": "run_id", "type": "string"}],
            "operations": [{"id": "h", "kind": "workflow_call", "description": "Chuyển.",
                            "params": {"target_workflow": target,
                                       "inputs": {"ticket": "${ticket}"},
                                       "item_key": "${ticket.key}"}}],
            "acceptance_criteria": [], "version": 1}


def two_workflow_pack(*, shared: bool = False) -> dict:
    pack = wire_pack(triggers=[])
    first = pack["workflows"][0]
    second = copy.deepcopy(first)
    second.update({"id": B, "name": "Xử lý ticket", "triggers": [{"kind": "handoff",
                                                                    "from": A}]})
    first["definition"]["steps"].append(
        {"id": "pass_on", "type": "ai_generated", "depends_on": [],
         "config": {"skill_spec": handoff_skill()}})
    pack["workflows"].append(second)
    if shared:
        pack.pop("tenant_id", None)
        pack["deployment"] = {"kind": "ho_shared", "tenants": [TENANT, "long_chau"]}
    return pack


def _step(store, wf: str, step_id: str) -> dict:  # noqa: F811
    definition = rows(store, "SELECT definition_json FROM workflows WHERE id = %s",
                      (wf,))[0]["definition_json"]
    return next(s for s in definition["steps"] if s["id"] == step_id)


def test_loader_compiles_workflow_call_to_a_handoff_step(store, temporal):  # noqa: F811
    seed_worker_pack(store, two_workflow_pack())
    step = _step(store, A, "pass_on")
    assert step["type"] == "handoff" and "config" not in step
    assert step["inputs"] == {"target_workflow": B, "inputs": {"ticket": "${ticket}"},
                              "item_key": "${ticket.key}"}
    assert step["handoff_origin"]["skill_id"] == "sk_wire_handoff"


def test_shared_pack_points_the_handoff_at_the_tenant_instance(store, temporal):  # noqa: F811
    seed_worker_pack(store, two_workflow_pack(shared=True))
    for tenant in (TENANT, "long_chau"):
        step = _step(store, f"{A}.{tenant}", "pass_on")
        assert step["inputs"]["target_workflow"] == f"{B}.{tenant}"


def test_spec_workflow_compiles_workflow_call_to_a_handoff_step():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    spec = handoff_skill()
    graph = {"nodes": [{"id": spec["skill_id"], "type": "action",
                        "data": {"label": spec["name"]}}], "edges": []}
    definition = build_workflow_definition(graph, [spec], workflow_id="wf_t", name="t")
    step = definition["steps"][0]
    assert step["type"] == "handoff" and step["inputs"]["target_workflow"] == B


# ── run-end metric ────────────────────────────────────────────────────────────

def _count(**labels) -> float:
    from services.runtime.factory_metrics import FACTORY_RUNS

    for metric in FACTORY_RUNS.collect():
        for sample in metric.samples:
            if sample.name.endswith("_total") and all(
                    sample.labels.get(k) == v for k, v in labels.items()):
                return sample.value
    return 0.0


def test_run_end_is_counted_once_with_the_starting_door(store, temporal, tmp_path,  # noqa: F811
                                                        monkeypatch):
    from services.runtime import store as store_mod
    from services.runtime.workflow import set_run_status

    monkeypatch.setattr(store_mod, "Store", lambda: store)  # the activity's own Store()
    seed_worker_pack(store, wire_pack(triggers=[]))
    run_id = store.create_run(workflow_id=A, workflow_version="", inputs={"chain": TENANT},
                              workspace=str(tmp_path), initiator="ticket_poll")
    labels = {"workflow": A, "trigger": "ticket", "outcome": "succeeded",
              "worker": "wk_dwf_wire"}
    before = _count(**labels)
    asyncio.run(set_run_status(run_id, "running"))
    assert _count(**labels) == before  # not terminal
    asyncio.run(set_run_status(run_id, "succeeded"))
    asyncio.run(set_run_status(run_id, "succeeded"))  # idempotent retry: not again
    asyncio.run(set_run_status(run_id, "failed"))     # rejected late downgrade: not counted
    assert _count(**labels) == before + 1
    assert _count(workflow=A, trigger="ticket", outcome="failed") == 0


def test_run_trigger_follows_the_door_stamp():
    from services.runtime.triggers.run_metrics import run_trigger

    assert run_trigger("handoff", {}) == "handoff"
    assert run_trigger("scheduler", {}) == "schedule"
    assert run_trigger("a.person", '{"plan_hash": "x"}') == "chat"
    assert run_trigger("a.person", {}) == "manual"


def test_workflow_helpers_moved_without_change():
    from services.runtime import workflow, workflow_step_policy

    for name in ("_describe_failure", "_is_fetch_step", "_retry_policy_for",
                 "_FETCH_ACTIVITIES", "_PRICE_CRAWLER_ACTIVITIES"):
        assert getattr(workflow, name) is getattr(workflow_step_policy, name)

