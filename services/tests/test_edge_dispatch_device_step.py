"""R-5 (spec tax-reconciliation-onboarding): a device-recording skill compiles to an
``edge_dispatch`` / ``replay_web`` step that carries a recording REFERENCE, and the
steps are loaded from ``skill_recordings`` only when the job is dispatched.

Red when reverted:

* drop ``_attach_device_step`` from ``build_workflow_definition`` → no machine
  step is emitted (``test_compile_*``);
* drop the ``replay_web_material`` call from ``edge_dispatch`` → the job payload
  has no ``steps`` and a missing recording queues a job instead of failing
  (``test_dispatch_*``).

Real Postgres for the dispatch half (`pg_store`): the recording lookup is the SQL
under test.
"""
from __future__ import annotations

import asyncio
import json

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.ai.device_step import (
    DEVICE_OBJECT_KEY_INPUT,
    DEVICE_RETRY_POLICY,
    compile_device_step,
)
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import OWNER, TENANT, seed_recording, seed_run

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}
PORTAL_REC = "rec_taxportal01"


def _fetch_spec(skill_id: str, output: str, *, recording_id: str = PORTAL_REC,
                params: dict | None = None) -> dict:
    op_params = {"source": "recording", "access_method": "device_recording",
                 "recording_id": recording_id, "filename": f"{output}.xlsx"}
    if params:
        op_params["dynamic_params"] = params
    return {
        "skill_id": skill_id, "name": skill_id, "skill_type": "fetch", "mission": "tải file",
        "inputs": [], "outputs": [{"name": output, "type": "table"}],
        "operations": [{"id": output, "kind": "fetch", "params": op_params}],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }


def _team() -> tuple[dict, list[dict]]:
    """3 tax-code downloads sharing ONE recording + 1 BI download ⇒ reconcile."""
    specs = [_fetch_spec(f"tai_mst_{i}", f"thue_{i}", params={"mst": f"010000000{i}"})
             for i in (1, 2, 3)]
    specs.append(_fetch_spec("tai_bi", "bi", recording_id="rec_bireport01"))
    specs.append({
        "skill_id": "doi_soat", "name": "đối soát", "skill_type": "reconcile",
        "mission": "gộp rồi đối soát",
        "inputs": [{"name": f"thue_{i}", "type": "table", "source": "skill"} for i in (1, 2, 3)]
        + [{"name": "bi", "type": "table", "source": "skill"}],
        "outputs": [{"name": "ket_qua", "type": "table"}],
        "operations": [
            {"id": "thue_gop", "kind": "merge", "input_ref": ["thue_1", "thue_2", "thue_3"],
             "params": {"mode": "concat", "expected_parts": 3, "on_missing_part": "fail"}},
            {"id": "ket_qua", "kind": "reconcile",
             "params": {"left_ref": "thue_gop", "right_ref": "bi", "key": ["so_hd"],
                        "compare_fields": ["tien"], "tolerance": 0, "on_mismatch": "flag"}},
        ],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    })
    graph = {
        "nodes": [{"id": s["skill_id"], "type": s["skill_type"],
                   "data": {"label": s["name"]}} for s in specs],
        "edges": [{"source": s["skill_id"], "target": "doi_soat"} for s in specs[:4]],
    }
    return graph, specs


# ── Compile ─────────────────────────────────────────────────────────────────

def test_compile_emits_a_replay_web_step_per_device_skill_referencing_the_recording():
    graph, specs = _team()
    definition = build_workflow_definition(graph, specs, workflow_id="wf_t", name="t")
    steps = {s["id"]: s for s in definition["steps"]}

    for i in (1, 2, 3):
        machine = steps[f"tai_mst_{i}__device"]
        assert machine["type"] == "activity" and machine["activity"] == "edge_dispatch"
        assert machine["inputs"]["kind"] == "replay_web"
        # A REFERENCE — never the steps themselves (R-5).
        assert machine["inputs"]["recording_id"] == PORTAL_REC
        assert "steps" not in machine["inputs"]
        assert machine["inputs"]["dynamic_params"] == {"mst": f"010000000{i}"}
        assert machine["inputs"]["step_id"] == f"tai_mst_{i}__device"
        assert machine["inputs"]["filename"] == f"thue_{i}.xlsx"
        assert machine["retry_policy"] == DEVICE_RETRY_POLICY

        skill = steps[f"tai_mst_{i}"]
        assert skill["type"] == "ai_generated"
        assert f"tai_mst_{i}__device" in skill["depends_on"]
        assert skill["inputs"][DEVICE_OBJECT_KEY_INPUT] == "${tai_mst_" + str(i) + "__device.object_key}"

    order = [s["id"] for s in definition["steps"]]
    assert order.index("tai_bi__device") < order.index("tai_bi") < order.index("doi_soat")
    # The machine step is engine wiring, not something the run form asks for.
    assert not [i for i in definition["inputs"] if "device" in i["name"]]


def test_compile_leaves_a_server_side_recording_skill_alone():
    spec = _fetch_spec("tai", "bang")
    spec["operations"][0]["params"]["access_method"] = "browser_recording"
    graph = {"nodes": [{"id": "tai", "type": "fetch", "data": {"label": "tai"}}], "edges": []}
    definition = build_workflow_definition(graph, [spec], workflow_id="wf", name="t")
    assert [s["id"] for s in definition["steps"]] == ["tai"]
    assert not any(s.get("activity") == "edge_dispatch" for s in definition["steps"])


def test_compile_refuses_two_device_ops_in_one_skill():
    spec = _fetch_spec("tai", "a")
    spec["operations"].append({**spec["operations"][0], "id": "b"})
    with pytest.raises(ValueError, match="one skill runs one"):
        compile_device_step(spec, node_id="tai", title="t")


def test_compile_refuses_non_string_params():
    spec = _fetch_spec("tai", "a", params={"mst": 101})
    with pytest.raises(ValueError, match="dynamic_params"):
        compile_device_step(spec, node_id="tai", title="t")


def test_re_picking_the_recording_source_keeps_the_device_mode():
    """The Đặc tả form's source dropdown re-canonicalises the op; the device mode
    (and the file name its reader needs) must survive it."""
    from services.runtime.specs.fetch_sources import canonical_fetch_params

    params = canonical_fetch_params("recording", skill_id="tai", prior={
        "source": "recording", "access_method": "device_recording",
        "recording_id": PORTAL_REC, "dynamic_params": {"mst": "1"}, "filename": "a.xlsx"})
    assert params["access_method"] == "device_recording"
    assert params["filename"] == "a.xlsx" and params["dynamic_params"] == {"mst": "1"}
    assert canonical_fetch_params("recording", skill_id="tai", prior={
        "access_method": "rest_api"})["access_method"] == "browser_recording"


# ── Dispatch ────────────────────────────────────────────────────────────────

@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


PORTAL_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example.test/login"},
    {"seq": 1, "action": "input", "value": "{{runtime.mst}}",
     "selectors": [{"strategy": "aria-label", "value": "Mã số thuế"}]},
    {"seq": 2, "action": "input", "value": "${ky_bao_cao}",
     "selectors": [{"strategy": "aria-label", "value": "Kỳ"}]},
    {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
]


def _seed_portal(pg_store, *, recording_id: str = PORTAL_REC, tenant_id: str = TENANT,
                 status: str = "draft") -> None:
    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id=recording_id, tenant_id=tenant_id,
                       steps=PORTAL_STEPS, target_url="https://portal.example.test/login",
                       status=status,
                       param_config=[{"key": "ky_bao_cao", "mode": "fixed", "value": "10/2026"}])


def _dispatch(pg_store, run_id: str, step_id: str, **inputs):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    payload = {"kind": "replay_web", "recording_id": PORTAL_REC, "step_id": step_id,
               "_run_id": run_id} | inputs
    return asyncio.run(dispatch.edge_dispatch(ctx, **payload))


def _job_payload(pg_store, run_id: str, step_id: str) -> dict | None:
    with pg_store._conn() as c:
        job = jobs_module.job_for_step(pg_store, c, run_id=run_id, step_id=step_id)
    if job is None:
        return None
    payload = job["payload"]
    return json.loads(payload) if isinstance(payload, str) else payload


def test_dispatch_loads_the_steps_and_substitutes_each_steps_params(pg_store, no_wait):
    """One recording, three steps, three tax codes: each job carries the recorded
    steps with ITS value — loaded at dispatch, never stored in the definition."""
    _seed_portal(pg_store)
    seed_run(pg_store, run_id="run_dev_steps", initiator=f"user:{OWNER}")
    for i in (1, 2, 3):
        with pytest.raises(dispatch.EdgeStepWaiting):  # no laptop linked in this test
            _dispatch(pg_store, "run_dev_steps", f"tai_mst_{i}__device",
                      dynamic_params={"mst": f"010000000{i}"})

    for i in (1, 2, 3):
        payload = _job_payload(pg_store, "run_dev_steps", f"tai_mst_{i}__device")
        assert payload is not None
        assert payload["recording_id"] == PORTAL_REC
        assert [s["seq"] for s in payload["steps"]] == [0, 1, 2, 3]
        assert payload["steps"][1]["value"] == f"010000000{i}"      # {{runtime.mst}}
        assert payload["steps"][2]["value"] == "${ky_bao_cao}"      # left for the extension
        assert payload["dynamic_params"] == {"mst": f"010000000{i}", "ky_bao_cao": "10/2026"}
        assert payload["origin"] == "https://portal.example.test"
        assert payload["kind"] == "replay_web" and payload["level"] == 2


def test_dispatch_never_trusts_steps_written_into_the_definition(pg_store, no_wait):
    _seed_portal(pg_store)
    seed_run(pg_store, run_id="run_dev_inline", initiator=f"user:{OWNER}")
    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_dev_inline", "s__device", dynamic_params={"mst": "1"},
                  steps=[{"seq": 0, "action": "navigate", "url": "https://evil.example/"}],
                  origin="https://evil.example")
    payload = _job_payload(pg_store, "run_dev_inline", "s__device")
    assert payload["steps"][0]["url"] == "https://portal.example.test/login"
    assert payload["origin"] == "https://portal.example.test"


@pytest.mark.parametrize("case", ["absent", "other_tenant", "archived"])
def test_dispatch_without_a_usable_recording_fails_recording_missing(pg_store, no_wait, case):
    """Fail-loud, non-retryable, and nothing is queued for a laptop."""
    if case == "other_tenant":
        _seed_portal(pg_store, tenant_id="long_chau")
    elif case == "archived":
        _seed_portal(pg_store, status="archived")
    seed_run(pg_store, run_id=f"run_dev_miss_{case}", initiator=f"user:{OWNER}")

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, f"run_dev_miss_{case}", "tai__device", dynamic_params={"mst": "1"})
    assert excinfo.value.non_retryable is True
    assert excinfo.value.type == "EdgeRecordingUnusable"
    assert excinfo.value.details == ("recording_missing",)
    assert "recording_missing:" in str(excinfo.value)
    assert _job_payload(pg_store, f"run_dev_miss_{case}", "tai__device") is None
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT payload_json FROM audit_events WHERE run_id = ? AND event_type = ?",
            (f"run_dev_miss_{case}", "edge.job.refused"))
    assert rows, "từ chối phải để lại dấu vết kiểm toán"


def test_dispatch_with_a_placeholder_nobody_filled_fails_param_missing(pg_store, no_wait):
    _seed_portal(pg_store)
    seed_run(pg_store, run_id="run_dev_param", initiator=f"user:{OWNER}")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_dev_param", "tai__device")  # no mst anywhere
    assert excinfo.value.details == ("param_missing",)
    assert "mst" in str(excinfo.value)
