"""Map (fan-out) step — compile, expand, collect, profiles, parts_missing (spec
``teach-recorded-workflow-e2e`` R-7 / R-20, D-7; ADR-0090).

Generic, NON-tax fixture: three warehouses (``generic_warehouse``), one stock-export
recording replayed once per warehouse, merged with ``concat``. Pure tests — no
Postgres (the store / route / run-start seam lives in ``test_teach_rec_map_param_sets``).

Each test is red when its rule is removed:

* stable child ids ``<body>__device[i]`` / ``<body>[i]`` (re-expansion ⇒ same ids);
* the map is done only when every child is done (collect waits; frontier binds it);
* an unexpanded map never runs as a no-op (frontier + in-process engine refuse it);
* ``login_policy = fresh`` ⇒ an isolated profile per row keyed on
  ``sha256(tenant|workflow|step|row_key)`` (never an account / label / value);
  ``shared`` and one-shot device steps ⇒ the default profile;
* a merge fed by the map gets ``expected_parts = N`` and fails closed with
  ``parts_missing`` when a part is missing;
* the legacy "N copied device steps" definition still compiles unchanged except for
  the explicit default profile.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime import map_step
from services.runtime.ai.device_step import DEVICE_OBJECT_KEY_INPUT
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.csv_io import read_excel_robust
from services.runtime.operations import merge as merge_op
from services.runtime.operations.base import OpContext

FIXTURE = Path(__file__).parent / "fixtures" / "teach_recorded" / "generic_warehouse"
WAREHOUSE_FILES = ("stock_wh_north.xlsx", "stock_wh_central.xlsx", "stock_wh_south.xlsx")
TENANT, WF = "tenant_wh", "wf_wh_stock"
MAP_ID, BODY_ID, MERGE_ID, LEDGER_ID = "lap_ton_kho", "tai_ton_kho", "gop_ton_kho", "tai_so_kho"
_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}


def _fetch_spec(skill_id: str, output: str, recording_id: str) -> dict:
    return {
        "skill_id": skill_id, "name": skill_id, "skill_type": "fetch", "mission": "tải file",
        "inputs": [], "outputs": [{"name": output, "type": "table"}],
        "operations": [{"id": output, "kind": "fetch", "params": {
            "source": "recording", "access_method": "device_recording",
            "recording_id": recording_id, "filename": f"{output}.xlsx"}}],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }


def _team(*, concurrency: int | None = None) -> tuple[dict, list[dict]]:
    """map(stock export) ⇒ merge concat; plus a one-shot ledger download."""
    specs = [
        _fetch_spec(BODY_ID, "ton_kho", "rec_wh_stock"),
        _fetch_spec(LEDGER_ID, "so_kho", "rec_wh_ledger"),
        {"skill_id": MERGE_ID, "name": "gộp", "skill_type": "transform", "mission": "gộp 3 kho",
         "inputs": [{"name": "ton_kho", "type": "table", "source": "skill"},
                    {"name": "so_kho", "type": "table", "source": "skill"}],
         "outputs": [{"name": "ton_kho_gop", "type": "table"}],
         "operations": [{"id": "ton_kho_gop", "kind": "merge", "input_ref": "ton_kho",
                         "params": {"mode": "concat"}}],
         "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1},
    ]
    map_data = {"label": "Tải tồn kho từng kho", "body": BODY_ID}
    if concurrency is not None:
        map_data["concurrency"] = concurrency
    graph = {
        "nodes": [{"id": BODY_ID, "type": "fetch", "data": {"label": "Tải tồn kho"}},
                  {"id": MAP_ID, "type": "map", "data": map_data},
                  {"id": LEDGER_ID, "type": "fetch", "data": {"label": "Tải sổ kho"}},
                  {"id": MERGE_ID, "type": "transform", "data": {"label": "Gộp"}}],
        "edges": [{"source": MAP_ID, "target": BODY_ID},        # containment edge
                  {"source": MAP_ID, "target": MERGE_ID},
                  {"source": LEDGER_ID, "target": MERGE_ID}],
    }
    return graph, specs


def _build(**kw) -> dict:
    graph, specs = _team(**kw)
    return build_workflow_definition(graph, specs, workflow_id=WF, name="Tồn kho 3 kho")


def _rows(n: int = 3) -> list[dict]:
    names = [("Kho Bắc", "KHO-A", "thukho.bac"), ("Kho Trung", "KHO-B", "thukho.trung"),
             ("Kho Nam", "KHO-C", "thukho.nam")]
    return [{"row_key": f"wpr_{i:016x}", "label": names[i][0],
             "values": {"ma_kho": names[i][1], "tai_khoan": names[i][2], "so_ngay": 30}}
            for i in range(n)]


def _param_set(rows=None, login_policy: str = "fresh") -> dict:
    return {"param_set_id": "wps_00000000000000aa", "rows": _rows() if rows is None else rows,
            "login_policy": login_policy}


def _expand(defn: dict, ps: dict | None = None) -> tuple[list[dict], list[dict]]:
    return map_step.expand_steps(copy.deepcopy(defn["steps"]), {MAP_ID: ps or _param_set()},
                                 tenant_id=TENANT, workflow_id=WF)


# ── compile ──────────────────────────────────────────────────────────────────

def test_compile_folds_the_body_into_one_map_step_and_rewires_the_consumer():
    defn = _build()
    steps = {s["id"]: s for s in defn["steps"]}
    assert BODY_ID not in steps and f"{BODY_ID}__device" not in steps
    m = steps[MAP_ID]
    assert m["kind"] == "map" and m["type"] == "noop"
    cfg = m["map"]
    assert cfg["concurrency"] == 1 and cfg["collect"] == "list" and cfg["on_item_error"] == "fail"
    assert cfg["body"]["device"]["inputs"]["recording_id"] == "rec_wh_stock"
    assert cfg["body"]["skill"]["id"] == BODY_ID and cfg["outputs"] == ["ton_kho"]
    merge = steps[MERGE_ID]
    assert MAP_ID in merge["depends_on"]
    assert merge["inputs"]["ton_kho"] == "${" + MAP_ID + ".ton_kho}"
    decl = {i["name"]: i for i in merge["config"]["skill_spec"]["inputs"]}
    assert decl["ton_kho"]["type"] == "file[]"      # a map yields one table per row
    assert decl["so_kho"]["type"] == "table"


def test_one_shot_device_step_gets_the_default_profile():
    steps = {s["id"]: s for s in _build()["steps"]}
    assert steps[f"{LEDGER_ID}__device"]["inputs"]["profile"] == {
        "mode": "default", "key": None, "label": None}


def test_map_body_must_be_a_device_download():
    graph, specs = _team()
    specs[0]["operations"][0]["params"]["access_method"] = "browser_recording"
    with pytest.raises(ValueError, match="device"):
        build_workflow_definition(graph, specs, workflow_id=WF, name="t")


@pytest.mark.parametrize("data, msg", [
    ({"body": BODY_ID, "collect": "first"}, "collect"),
    ({"body": BODY_ID, "on_item_error": "skip"}, "on_item_error"),
    ({"body": BODY_ID, "concurrency": 0}, "concurrency"),
    ({}, "body"),
])
def test_unsupported_map_options_fail_the_build(data, msg):
    graph, specs = _team()
    graph["nodes"][1]["data"] = data
    with pytest.raises(ValueError, match=msg):
        build_workflow_definition(graph, specs, workflow_id=WF, name="t")


def test_legacy_n_copy_device_steps_still_compile_with_the_default_profile():
    """OQ-2 fallback (N steps sharing one recording) keeps working (D-7)."""
    specs = [_fetch_spec(f"tai_kho_{i}", f"kho_{i}", "rec_wh_stock") for i in (1, 2, 3)]
    graph = {"nodes": [{"id": s["skill_id"], "type": "fetch", "data": {}} for s in specs],
             "edges": []}
    defn = build_workflow_definition(graph, specs, workflow_id=WF, name="t")
    devices = [s for s in defn["steps"] if s.get("activity") == "edge_dispatch"]
    assert [d["id"] for d in devices] == [f"tai_kho_{i}__device" for i in (1, 2, 3)]
    assert all(d["inputs"]["profile"]["mode"] == "default" for d in devices)
    assert not any(map_step.is_map_step(s) for s in defn["steps"])


# ── expand ───────────────────────────────────────────────────────────────────

def test_expansion_ids_are_stable_and_one_job_per_row():
    defn = _build()
    first, events = _expand(defn)
    again, _ = _expand(defn)
    ids = [s["id"] for s in first]
    assert ids == [s["id"] for s in again]                       # retry ⇒ same (run, step)
    for i in range(3):
        assert f"{BODY_ID}__device[{i}]" in ids and f"{BODY_ID}[{i}]" in ids
    devices = [s for s in first if s.get("activity") == "edge_dispatch"
               and s.get("map_of") == MAP_ID]
    assert [d["inputs"]["step_id"] for d in devices] == [
        f"{BODY_ID}__device[{i}]" for i in range(3)]
    skill = next(s for s in first if s["id"] == f"{BODY_ID}[1]")
    assert skill["inputs"][DEVICE_OBJECT_KEY_INPUT] == "${" + BODY_ID + "__device[1].object_key}"
    assert {e["step_id"] for e in events} == {MAP_ID}
    assert [(e["index"], e["total"], e["row_label"]) for e in events] == [
        (0, 3, "Kho Bắc"), (1, 3, "Kho Trung"), (2, 3, "Kho Nam")]


def test_row_values_reach_the_job_as_strings_and_map_item_is_set():
    first, _ = _expand(_build())
    dev = next(s for s in first if s["id"] == f"{BODY_ID}__device[2]")
    assert dev["inputs"]["dynamic_params"] == {
        "ma_kho": "KHO-C", "tai_khoan": "thukho.nam", "so_ngay": "30"}
    assert dev["inputs"]["map_item"] == {"step_id": MAP_ID, "index": 2, "total": 3,
                                         "row_label": "Kho Nam", "row_key": _rows()[2]["row_key"]}


def test_concurrency_one_chains_device_children_after_the_previous_one():
    first, _ = _expand(_build())
    deps = {s["id"]: s.get("depends_on") or [] for s in first}
    assert deps[f"{BODY_ID}__device[1]"][-1] == f"{BODY_ID}__device[0]"
    assert deps[f"{BODY_ID}__device[2]"][-1] == f"{BODY_ID}__device[1]"
    two, _ = _expand(_build(concurrency=2))
    deps2 = {s["id"]: s.get("depends_on") or [] for s in two}
    assert f"{BODY_ID}__device[0]" not in deps2[f"{BODY_ID}__device[1]"]
    assert deps2[f"{BODY_ID}__device[2]"][-1] == f"{BODY_ID}__device[0]"


def test_collect_waits_for_every_child_and_merge_gets_expected_parts():
    first, _ = _expand(_build())
    collect = next(s for s in first if s["id"] == MAP_ID)
    assert collect["kind"] == "map_collect"
    assert collect["depends_on"] == [f"{BODY_ID}[{i}]" for i in range(3)]
    merge = next(s for s in first if s["id"] == MERGE_ID)
    params = merge["config"]["skill_spec"]["operations"][0]["params"]
    assert params["expected_parts"] == 3 and params["on_missing_part"] == "fail"


def test_profile_key_is_a_hash_of_ids_never_an_account():
    rows = _rows()
    first, _ = _expand(_build())
    for i, row in enumerate(rows):
        dev = next(s for s in first if s["id"] == f"{BODY_ID}__device[{i}]")
        profile = dev["inputs"]["profile"]
        expected = hashlib.sha256(
            f"{TENANT}|{WF}|{MAP_ID}|{row['row_key']}".encode()).hexdigest()
        assert profile == {"mode": "isolated", "key": expected, "label": row["label"]}
        blob = profile["key"]
        for leak in (row["label"], *map(str, row["values"].values())):
            assert leak not in blob
    keys = {next(s for s in first if s["id"] == f"{BODY_ID}__device[{i}]")
            ["inputs"]["profile"]["key"] for i in range(3)}
    assert len(keys) == 3                                         # never shared between rows


def test_profile_follows_the_row_key_not_its_position_or_label():
    rows = _rows()
    reordered = [dict(rows[2], label="Kho Nam (mới)"), rows[0], rows[1]]
    first, _ = _expand(_build())
    second, _ = _expand(_build(), _param_set(reordered))
    key_of = {s["inputs"]["map_item"]["row_key"]: s["inputs"]["profile"]["key"]
              for s in first + second if s.get("map_of") == MAP_ID and "map_item" in s["inputs"]}
    assert len(key_of) == 3
    moved = next(s for s in second if s["id"] == f"{BODY_ID}__device[0]")
    original = next(s for s in first if s["id"] == f"{BODY_ID}__device[2]")
    assert moved["inputs"]["profile"]["key"] == original["inputs"]["profile"]["key"]


def test_shared_login_policy_uses_the_default_profile():
    first, _ = _expand(_build(), _param_set(login_policy="shared"))
    for i in range(3):
        dev = next(s for s in first if s["id"] == f"{BODY_ID}__device[{i}]")
        assert dev["inputs"]["profile"]["mode"] == "default"
        assert dev["inputs"]["profile"]["key"] is None


def test_profile_key_rejects_ambiguous_parts():
    with pytest.raises(ValueError):
        map_step.profile_key(TENANT, WF, MAP_ID, "")
    with pytest.raises(ValueError):
        map_step.profile_key("a|b", WF, MAP_ID, "wpr_01")


@pytest.mark.parametrize("ps, msg", [
    (None, "no active parameter list"),
    ({"rows": [], "login_policy": "fresh"}, "empty"),
    ({"rows": [{"label": "x", "values": {}}], "login_policy": "fresh"}, "row_key"),
    ({"rows": _rows(), "login_policy": "sometimes"}, "login_policy"),
])
def test_a_map_without_a_usable_list_fails_loud(ps, msg):
    defn = _build()
    with pytest.raises(map_step.MapStepError, match=msg):
        map_step.expand_steps(copy.deepcopy(defn["steps"]), {MAP_ID: ps} if ps else {},
                              tenant_id=TENANT, workflow_id=WF)


# ── frontier (Temporal body) + in-process engine ─────────────────────────────

class _Host:
    """``_run_frontier`` host: a device step 'downloads', a skill child yields its table."""

    def __init__(self, skip: str | None = None) -> None:
        self.calls: list[str] = []
        self.skip = skip

    async def _execute_step(self, step, vars_, outputs, **_kw):
        sid = step["id"]
        self.calls.append(sid)
        if sid == self.skip:
            result = {"skipped": True}
        elif step.get("activity") == "edge_dispatch":
            result = {"object_key": f"edge/{sid}.xlsx"}
        elif step.get("map_of"):
            result = {"ton_kho": [{"kho": sid}]}
        else:
            result = {"ran": True}
        vars_[sid] = outputs[sid] = result
        return "continue"


def _run(steps: list[dict], host) -> tuple[dict, dict]:
    from services.runtime.workflow_frontier import FrontierSchedulerMixin

    class H(FrontierSchedulerMixin):
        _execute_step = host._execute_step

    vars_: dict = {}
    outputs: dict = {}
    ctl = asyncio.run(H()._run_frontier(
        steps, vars_, outputs, run_id="run_wh", inputs={}, guard=None, fail_loud_refs=True,
        route_fetch=False, fetch_task_queue=""))
    assert ctl == "done"
    return vars_, outputs


def test_frontier_binds_the_map_output_after_every_child():
    first, _ = _expand(_build())
    host = _Host()
    vars_, outputs = _run(first, host)
    assert MAP_ID not in host.calls                       # collect issues no command
    assert host.calls.index(MERGE_ID) > max(host.calls.index(f"{BODY_ID}[{i}]") for i in range(3))
    out = vars_[MAP_ID]
    assert outputs[MAP_ID] is out
    assert out["expected_parts"] == 3 and out["total"] == 3
    assert out["ton_kho"] == [[{"kho": f"{BODY_ID}[{i}]"}] for i in range(3)]
    assert [p["ok"] for p in out["parts"]] == [True, True, True]
    assert "parts" not in vars_ and "expected_parts" not in vars_  # never flattened


def test_a_skipped_child_leaves_a_hole_the_merge_will_name():
    first, _ = _expand(_build())
    vars_, _ = _run(first, _Host(skip=f"{BODY_ID}[1]"))
    out = vars_[MAP_ID]
    assert out["ton_kho"][1] is None and [p["ok"] for p in out["parts"]] == [True, False, True]


def test_frontier_refuses_an_unexpanded_map():
    from temporalio.exceptions import ApplicationError

    with pytest.raises(ApplicationError, match="MAP_NOT_EXPANDED"):
        _run(copy.deepcopy(_build()["steps"]), _Host())


def test_in_process_engine_refuses_map_steps_by_name():
    from services.runtime.dag_scheduler import DAGScheduler
    from services.runtime.dsl import WorkflowDefinition

    defn = _build()
    wf = WorkflowDefinition.model_validate({k: defn[k] for k in ("id", "name", "version",
                                                                  "steps")})
    with pytest.raises(ValueError, match="Temporal engine only"):
        DAGScheduler(wf, lambda s: None)


# ── merge: expected_parts from the list, fail-closed parts_missing ───────────

def _warehouse_frames() -> list[pd.DataFrame]:
    return [read_excel_robust(FIXTURE / name) for name in WAREHOUSE_FILES]


def _merge(params: dict, data) -> pd.DataFrame:
    return asyncio.run(merge_op.execute(params, data, OpContext(expr=None)))


def test_three_warehouse_parts_concat_to_the_fixture_total():
    summary = json.loads((FIXTURE / "expected" / "summary.json").read_text("utf-8"))
    frames = _warehouse_frames()
    assert [len(f) for f in frames] == summary["W1"]["parts"]
    out = _merge({"mode": "concat", "expected_parts": 3, "on_missing_part": "fail"}, frames)
    assert len(out) == summary["W1"]["rows_out"]


def test_a_missing_part_fails_closed_with_parts_missing():
    frames = _warehouse_frames()
    with pytest.raises(merge_op.PartsMissing, match="parts_missing: expected 3 parts, got 2") as ei:
        _merge({"mode": "concat", "expected_parts": 3, "on_missing_part": "fail"},
               [frames[0], None, frames[2]])
    assert ei.value.code == "parts_missing" and (ei.value.expected, ei.value.got) == (3, 2)


def test_parts_missing_is_named_before_an_uncoerced_sibling():
    with pytest.raises(merge_op.PartsMissing):
        _merge({"mode": "concat", "expected_parts": 3}, [None, [{"a": 1}], None])


def test_expected_parts_must_be_an_integer():
    with pytest.raises(merge_op.OperationError, match="integer"):
        _merge({"mode": "concat", "expected_parts": "${lap_ton_kho.expected_parts}"},
               _warehouse_frames())


def test_map_step_module_level_imports_are_sandbox_safe():
    """``workflow_frontier`` imports ``map_step`` inside the Temporal sandbox: only
    stdlib at module level (I/O imports stay inside the functions that run in
    activities), and no non-deterministic call in ``collect``."""
    import ast

    tree = ast.parse(Path(map_step.__file__).read_text(encoding="utf-8"))
    roots = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots.add("." if node.level else (node.module or "").split(".")[0])
    assert roots <= {"__future__", "copy", "hashlib", "json", "logging", "re", "typing"}
    collect_src = ast.get_source_segment(Path(map_step.__file__).read_text("utf-8"), next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "collect"))
    for banned in ("datetime", "time.", "random", "uuid", "secrets", "import "):
        assert banned not in collect_src

