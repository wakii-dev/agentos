"""Review patch PB — map fan-out hardening (spec teach-recorded-workflow-e2e R-7 / R-20,
D-7; review MAP-6, MAP-7, MAP-9, MAP-10, MAP-13, MAP-16). Non-tax fixture (warehouses).

| Test | Red when… |
|---|---|
| a hole in a list collapsed for a single-frame op is ``parts_missing`` | ``_collapse_to_frame`` passes the list through (generic type error) |
| a merge fed through a LIST input_ref gets ``expected_parts``; a non-dict op is skipped | only a str ref is stamped / ``AttributeError`` |
| a 2-hop consumer's ref to a body output is rewritten to the map | only direct dependents are rewritten |
| a stale row fails expansion BEFORE any child / event | rows are not re-validated against the current schema |
| a second writer of one list waits for the first | no per-list lock (concurrent first PUTs ⇒ 500) |
| an activation draft with a malformed row is a coded refusal | ``KeyError`` / ``AttributeError`` ⇒ 500 |
| ``map_step`` stays under its size budget after the split | the metric code moves back |
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pandas as pd
import pytest
from temporalio.exceptions import ApplicationError

from services.api.config_tunables import get_map_max_rows
from services.runtime import map_step
from services.runtime import workflow_param_sets_store as store_mod
from services.tests.test_teach_rec_map_compile import MAP_ID
from services.tests.test_teach_rec_map_param_sets import (  # noqa: F401 — fixture by import
    ROWS, TENANT, WF, _put, _seed_run, _seed_workflow, api,
)

# ── MAP-6: fail closed on a missing part ─────────────────────────────────────


def test_a_hole_in_a_collapsed_list_is_parts_missing():
    from services.runtime.operations.merge import PartsMissing
    from services.runtime.specs.interpreter import _collapse_to_frame

    frame = pd.DataFrame({"a": [1]})
    with pytest.raises(PartsMissing) as caught:
        _collapse_to_frame([frame, None, frame])
    assert (caught.value.expected, caught.value.got, caught.value.code) == (3, 2, "parts_missing")
    assert len(_collapse_to_frame([frame, frame])) == 2  # a whole list still concatenates


def test_a_merge_fed_through_a_list_ref_gets_expected_parts_and_odd_ops_are_skipped():
    step = {"id": "gop", "inputs": {"ton_kho": "${" + MAP_ID + ".ton_kho}", "so": "${x}"},
            "config": {"skill_spec": {"operations": [
                "not-an-op",
                {"id": "m", "kind": "merge", "input_ref": ["ton_kho", "so"]},
                {"id": "t", "kind": "transform", "input_ref": "ton_kho"}]}}}
    map_step._set_expected_parts([step], {MAP_ID: 3})
    ops = step["config"]["skill_spec"]["operations"]
    assert ops[1]["params"] == {"expected_parts": 3, "on_missing_part": "fail"}
    assert "params" not in ops[2]


def test_a_two_hop_consumers_ref_to_a_body_output_is_rewritten_to_the_map():
    body, mid = "tai", "lap"
    steps = [
        {"id": body, "type": "ai_generated", "inputs": {},
         "config": {"skill_spec": {"outputs": [{"name": "ton_kho", "type": "table"}]}}},
        {"id": f"{body}__device", "activity": "edge_dispatch",
         "inputs": {"kind": "replay_web", "recording_id": "rec_x"}},
        {"id": mid, "type": "noop"},
        {"id": "loc", "depends_on": [mid], "inputs": {"t": "${ton_kho}"}},
        {"id": "bao_cao", "depends_on": ["loc"], "inputs": {"goc": "${ton_kho}",
                                                            "kq": "${loc.out}"}},
    ]
    nodes = [{"id": mid, "type": "map", "data": {"body": body}}]
    out = {s["id"]: s for s in map_step.compile_map_steps(steps, nodes, {})}
    assert out["loc"]["inputs"]["t"] == "${lap.ton_kho}"
    assert out["bao_cao"]["inputs"] == {"goc": "${lap.ton_kho}", "kq": "${loc.out}"}


# ── MAP-7: rows against the body recording's CURRENT schema ─────────────────

def test_a_stale_row_fails_expansion_before_any_child_or_event(api, monkeypatch):
    _, _, store = api
    defn = _seed_workflow(store)
    assert _put(api, ROWS).status_code == 200
    with store._conn() as c:  # the recording's schema moved on: KHO-C is gone
        row = dict(store._fetchone(c, "SELECT dynamic_param_config FROM skill_recordings "
                                      "WHERE id = ?", ("rec_wh_stock",)))
        schema = row["dynamic_param_config"]
        schema = schema if isinstance(schema, dict) else json.loads(schema)
        schema["params"][0]["enum_values"] = ["KHO-A", "KHO-B"]
        store._exec(c, "UPDATE skill_recordings SET dynamic_param_config = ? WHERE id = ?",
                    (store._json(schema), "rec_wh_stock"))
    published: list = []
    monkeypatch.setattr(map_step, "publish_map_item", lambda **kw: published.append(kw))
    with pytest.raises(ApplicationError) as caught:
        store_mod.expand_maps_for_run(store, defn, run_id=_seed_run(store))
    assert caught.value.type == "MAP_EXPANSION_FAILED" and caught.value.non_retryable
    assert "param_invalid" in str(caught.value) and published == []


# ── MAP-9: writers of one list are serialised ───────────────────────────────

def test_a_second_writer_of_one_list_waits_for_the_first(api):
    _, _, store = api
    _seed_workflow(store)
    done = threading.Event()
    errors: list = []

    def write():
        try:
            store_mod.replace_rows(store, tenant_id=TENANT, workflow_id=WF, step_id=MAP_ID,
                                   rows=[{"label": "Kho Bắc", "values": {"ma_kho": "KHO-A"}}],
                                   login_policy="fresh", actor="test")
        except Exception as exc:  # noqa: BLE001 — surfaced by the assert below
            errors.append(exc)
        finally:
            done.set()

    with store._conn() as c:  # "the first writer" holds the list's lock
        store._exec(c, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (store_mod.lock_key(TENANT, WF, MAP_ID),))
        worker = threading.Thread(target=write)
        worker.start()
        assert not done.wait(1.0), "a second writer must wait for the list's lock"
    assert done.wait(15.0) and errors == []
    worker.join()
    with store._conn() as c:
        n = dict(store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_param_sets WHERE tenant_id = ? AND "
               "workflow_id = ? AND step_id = ? AND status = 'active'", (TENANT, WF, MAP_ID)))
    assert n["n"] == 1


# ── MAP-10: the activation door validates the draft's shape ─────────────────

@pytest.mark.parametrize("draft", [
    {"rows": [{"values": {"ma_kho": "KHO-A"}}]},                       # no label
    {"rows": ["KHO-A"]},                                               # not an object
    # > the row ceiling (AGENTOS_MAP_MAX_ROWS, default 500 — cowork-sheet-row-enrich H6)
    {"rows": [{"label": f"Kho {i}", "values": {}} for i in range(get_map_max_rows() + 1)]},
    ["KHO-A"],
])
def test_a_malformed_activation_draft_is_a_coded_refusal(draft):
    from services.api._teach_activation_extras import (
        ActivationExtrasInvalid, _validated_param_sets,
    )

    definition = {"steps": [{"id": MAP_ID, "kind": "map", "type": "noop", "map": {}}]}
    with pytest.raises(ActivationExtrasInvalid) as caught:
        _validated_param_sets(None, tenant_id=TENANT, definition=definition,
                              drafts={MAP_ID: draft})
    assert caught.value.part == f"paramSets.{MAP_ID}"
    assert caught.value.errors[0]["type"] == "param_invalid"


# ── MAP-13: the module split keeps the budget ───────────────────────────────

def test_map_step_stays_under_its_size_budget():
    assert len(Path(map_step.__file__).read_text(encoding="utf-8").splitlines()) <= 500
