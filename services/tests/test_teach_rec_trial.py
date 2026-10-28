"""Trial evidence of a machine step — R-10 / D-9 (spec teach-recorded-workflow-e2e, T-4).

Red when removed:
* a FRESH passing test replay (same recording version + parameter-schema hash) feeds
  the machine skill's fetch op in the Mode-B trial, so it runs for real (not simulated);
* a re-recorded / re-parameterised step has no evidence (``stale``) and stays simulated,
  which the activation gate refuses; no replay at all is ``missing``.
"""
from __future__ import annotations

import json

import pandas as pd
import pytest

from services.runtime.activities import device_download
from services.runtime.ai.trial_device_evidence import device_evidence
from services.runtime.ai.trial_runner import run_real_trial
from services.runtime.devices.replay_test import param_schema_hash
from services.tests._de_support import TENANT
from services.tests._teach_rec_device_support import seed_recording

SESSION = "ts_trial_dev_1"
TABLE = pd.DataFrame({"Mã": ["A", "B"], "Số tiền": [10, 20]})
_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}


def _skill(step_key: str = "s_fetch") -> dict:
    spec = {
        "skill_id": step_key, "name": "Tải bảng kê", "skill_type": "fetch",
        "mission": "tải file", "inputs": [], "outputs": [{"name": "bang_ke", "type": "table"}],
        "operations": [{"id": "bang_ke", "kind": "fetch", "params": {
            "source": "recording", "access_method": "device_recording",
            "recording_id": "rec_tr"}}],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }
    return {"id": step_key, "name": spec["name"], "skill_spec": spec,
            "config_draft": {"step_key": step_key}}


def _replay(pg_store, *, verdict: str = "pass", version: int = 1, config=None) -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
            "step_key, recording_id, recording_version, verdict, object_key, param_schema_hash, "
            "created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"etr_{verdict}{version:012d}", TENANT, SESSION, "s_fetch", "rec_tr", version,
             verdict, "edge/fptshop/etr/s_fetch/output.bin",
             param_schema_hash(config if config is not None else []), "finance.lead"))


@pytest.fixture()
def table(monkeypatch):
    seen: list[str] = []

    def load(store, key, **kw):
        seen.append(key)
        return TABLE.copy()

    monkeypatch.setattr(device_download, "load_device_table", load)
    return seen


def test_a_fresh_pass_feeds_the_fetch_op(pg_store, table):
    seed_recording(pg_store, recording_id="rec_tr", steps=[{"seq": 1, "action": "navigate",
                   "url": "https://p.example.test"}], config=[])
    _replay(pg_store)

    data, evidence = device_evidence(_skill(), store=pg_store, tenant_id=TENANT,
                                     teach_session_id=SESSION)

    assert evidence["status"] == "pass" and evidence["test_replay_id"].startswith("etr_")
    assert list(data) == ["bang_ke"] and list(data["bang_ke"].columns) == ["Mã", "Số tiền"]
    assert table == ["edge/fptshop/etr/s_fetch/output.bin"]


def test_a_newer_recording_version_makes_the_evidence_stale(pg_store, table):
    seed_recording(pg_store, recording_id="rec_tr", steps=[{"seq": 1, "action": "navigate",
                   "url": "https://p.example.test"}], config=[], version=2)
    _replay(pg_store, version=1)
    data, evidence = device_evidence(_skill(), store=pg_store, tenant_id=TENANT,
                                     teach_session_id=SESSION)
    assert (data, evidence) == ({}, {"status": "stale"}) and table == []


def test_a_changed_parameter_schema_makes_the_evidence_stale(pg_store, table):
    schema = {"schema_version": 2, "params": [
        {"key": "k", "label": "K", "type": "text", "mode": "runtime", "required": True}]}
    seed_recording(pg_store, recording_id="rec_tr", steps=[{"seq": 1, "action": "navigate",
                   "url": "https://p.example.test"}], config=schema)
    _replay(pg_store, config=[])  # pinned to the OLD (empty) schema
    assert device_evidence(_skill(), store=pg_store, tenant_id=TENANT,
                           teach_session_id=SESSION)[1] == {"status": "stale"}


def test_no_passing_replay_is_missing_and_a_non_machine_skill_is_untouched(pg_store, table):
    seed_recording(pg_store, recording_id="rec_tr", steps=[], config=[])
    _replay(pg_store, verdict="fail")
    assert device_evidence(_skill(), store=pg_store, tenant_id=TENANT,
                           teach_session_id=SESSION) == ({}, {"status": "missing"})
    plain = {"id": "x", "skill_spec": {"operations": [{"id": "t", "kind": "transform"}]}}
    assert device_evidence(plain, store=pg_store, tenant_id=TENANT,
                           teach_session_id=SESSION) == ({}, None)


def _trial(pg_store, **kw):
    skill = _skill()
    team = {"skills": [skill]}
    graph = {"nodes": [{"id": skill["id"]}], "edges": []}
    return run_real_trial(team, graph, mode="B", run_id=f"trial_{SESSION}", tenant_id=TENANT,
                          store=pg_store, **kw)["data"]


def test_the_mode_b_trial_runs_a_machine_step_for_real_on_its_evidence(pg_store, table):
    seed_recording(pg_store, recording_id="rec_tr", steps=[{"seq": 1, "action": "navigate",
                   "url": "https://p.example.test"}], config=[])
    _replay(pg_store)

    with_evidence = _trial(pg_store, teach_session_id=SESSION)
    without = _trial(pg_store)

    result = with_evidence["results"][0]
    assert result["mode"] == "executed" and result["status"] == "pass", json.dumps(result)
    assert result["device_evidence"]["status"] == "pass"
    assert with_evidence["real_pass"] is True
    assert without["results"][0]["mode"] == "simulated" and without["real_pass"] is False
    assert without["results"][0]["device_evidence"] == {"status": "missing"}


# ── S1-I (S1-C request 4): a map step in a trial ────────────────────────────

MAP_GRAPH = {"nodes": [{"id": "up"}, {"id": "map_0", "type": "map", "data": {"body": "s_fetch"}},
                       {"id": "s_fetch"}, {"id": "consumer"}],
             "edges": [{"source": "up", "target": "map_0"},
                       {"source": "map_0", "target": "consumer"},
                       {"source": "map_0", "target": "s_fetch"}]}


def test_a_trial_folds_a_map_onto_its_body_so_the_consumer_waits_for_it():
    """Unexpanded outside a run, the map's body must still run BEFORE the map's
    consumers — else a consumer reads a sample frame instead of the downloaded one."""
    from services.runtime.ai.trial_map import fold_maps_onto_bodies
    from services.runtime.ai.trial_runner import _topological_order

    folded = fold_maps_onto_bodies(MAP_GRAPH)
    assert [n["id"] for n in folded["nodes"]] == ["up", "s_fetch", "consumer"]
    assert [(e["source"], e["target"]) for e in folded["edges"]] == [
        ("up", "s_fetch"), ("s_fetch", "consumer")]
    assert _topological_order(MAP_GRAPH) == ["up", "s_fetch", "consumer"]
    assert fold_maps_onto_bodies({"nodes": [{"id": "a"}], "edges": []}) == {
        "nodes": [{"id": "a"}], "edges": []}


def test_a_mode_b_trial_runs_a_map_body_once_on_its_evidence(pg_store, table):
    seed_recording(pg_store, recording_id="rec_tr", steps=[{"seq": 1, "action": "navigate",
                   "url": "https://p.example.test"}], config=[])
    _replay(pg_store)
    graph = {"nodes": [{"id": "map_0", "type": "map", "data": {"body": "s_fetch"}},
                       {"id": "s_fetch"}],
             "edges": [{"source": "map_0", "target": "s_fetch"}]}
    data = run_real_trial({"skills": [_skill()]}, graph, mode="B", run_id=f"trial_{SESSION}",
                          tenant_id=TENANT, store=pg_store, teach_session_id=SESSION)["data"]
    assert [r["skill_id"] for r in data["results"]] == ["s_fetch"]
    assert data["results"][0]["status"] == "pass" and data["real_pass"] is True


def test_the_trial_route_hands_the_teach_session_to_a_mode_b_trial():
    """S1-I (S1-D request 1), structural on the AST like
    ``test_routes_teams_trial_lifecycle_pg``: without ``teach_session_id`` the Mode B
    trial cannot find a machine step's test-replay evidence — every device step reads
    ``device_evidence: missing`` and the publish gate never opens."""
    import ast
    import inspect
    import textwrap

    from services.api.routes_teams_trial import trial_run

    tree = ast.parse(textwrap.dedent(inspect.getsource(trial_run)))
    kwargs = [node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "run_kwargs" for t in node.targets)
              and isinstance(node.value, ast.Dict) and node.value.keys]
    assert len(kwargs) == 1
    pairs = {k.value: v for k, v in zip(kwargs[0].keys, kwargs[0].values)
             if isinstance(k, ast.Constant)}
    assert isinstance(pairs.get("teach_session_id"), ast.Name)
    assert pairs["teach_session_id"].id == "session_id"


# ── a recorded form submit (MCP R-8): evidence through the SAME rule, no file ───

def _submit_skill(step_key: str = "s_form") -> dict:
    spec = {
        "skill_id": step_key, "name": "Gửi biểu mẫu", "skill_type": "action",
        "mission": "gửi biểu mẫu", "inputs": [], "outputs": [{"name": "ket_qua", "type": "json"}],
        "operations": [{"id": "op_submit", "kind": "tool_call", "params": {
            "source": "recording", "access_method": "device_recording",
            "recording_id": "rec_form"}}],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }
    return {"id": step_key, "name": spec["name"], "skill_spec": spec,
            "config_draft": {"step_key": step_key}}


def _submit_pass(pg_store) -> None:
    """A write recording's test replay stops at the submit point and passes with NO file
    (``replay_test_ingest``)."""
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
            "step_key, recording_id, recording_version, verdict, object_key, param_schema_hash, "
            "created_by) VALUES (?,?,?,?,?,?,'pass',NULL,?,?)",
            ("etr_form00000001", TENANT, SESSION, "s_form", "rec_form", 1,
             param_schema_hash([]), "finance.lead"))


def test_a_form_submit_step_reports_its_pass_without_a_file(pg_store, table):
    """Red when ``device_evidence`` reads only download ops: a submit step then has no
    evidence at all and the Portal gate stays locked ("chưa chạy thử") after a passing
    "Chạy thử bước này", while activate (``device_step_readiness``) accepts it."""
    seed_recording(pg_store, recording_id="rec_form", steps=[], config=[],
                   session=SESSION, effect="write")
    assert device_evidence(_submit_skill(), store=pg_store, tenant_id=TENANT,
                           teach_session_id=SESSION) == ({}, {"status": "missing"})
    _submit_pass(pg_store)
    assert device_evidence(_submit_skill(), store=pg_store, tenant_id=TENANT,
                           teach_session_id=SESSION) == (
        {}, {"status": "pass", "test_replay_id": "etr_form00000001"})
    assert table == []  # no file to read for a submit


def test_the_mode_b_trial_row_of_a_submit_step_carries_its_evidence(pg_store, table):
    seed_recording(pg_store, recording_id="rec_form", steps=[], config=[],
                   session=SESSION, effect="write")
    _submit_pass(pg_store)
    skill = _submit_skill()
    data = run_real_trial({"skills": [skill]}, {"nodes": [{"id": skill["id"]}], "edges": []},
                          mode="B", run_id=f"trial_{SESSION}", tenant_id=TENANT,
                          store=pg_store, teach_session_id=SESSION)["data"]
    row = next(r for r in data["results"] if r["skill_id"] == "s_form")
    assert row["device_evidence"] == {"status": "pass", "test_replay_id": "etr_form00000001"}
