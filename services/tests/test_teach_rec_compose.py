"""T-8 composer (spec ``teach-recorded-workflow-e2e`` R-2 / R-7 / R-5 / R-15, D-2): from an
analysis of a described process, the ONE classic composer (``op_to_skill``) proposes the
whole chain — a MAP over one device download (the per-item list is data), a one-shot
device download, a merge consuming the map, per-source preparation, reconcile, report and
a notify WITH its spec.

The LLM part is replaced by the repo's deterministic analysis double — a fixture analysis
(the ``device_recon`` / ``mcp_onboarding`` lane pattern): no network, no paid API. Two
domains (an e-invoice-shaped fixture and ``generic_warehouse``) prove the structure is
generic. Pure tests — no Postgres.

Red when removed:
* ``_device_map.build_map_group`` / ``_compose_sources`` iterate branch → the R-2 test sees
  no map (one plain device step) and the node count changes;
* data-flow placement (``_column_ownership.place_ops``) → the per-source transforms move
  after the reconcile and the wiring assertions fail;
* ``_mcp_compose.NOTIFY_CONFIG`` → notify node / card lose ``channel: fptchat``;
* ``param_proposals`` relative defaults → the date proposals lose ``M-1:SOM/EOM``.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime import map_step
from services.runtime.ai._column_ownership import Stream, place_ops
from services.runtime.ai._device_map import iterate_of, param_proposals
from services.runtime.ai.device_step import device_fetch_ops
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.recording_params import (
    LAST_MONTH_END,
    LAST_MONTH_START,
    validate_schema,
)
from services.runtime.specs.validator import validate_skill_spec

FIXTURES = Path(__file__).parent / "fixtures" / "teach_recorded"
EIGHT_STEP = FIXTURES / "compose_analysis.json"
WAREHOUSE = FIXTURES / "generic_warehouse" / "compose_analysis.json"


def _analysis(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _compose(path: Path) -> dict:
    result = compose_team_from_analysis(_analysis(path), name="Quy trình thử")
    assert result["ok"], result
    return result["data"]


def _kind(spec: dict) -> str:
    return (spec.get("operations") or [{}])[0].get("kind", "")


def _structure(data: dict) -> dict:
    """The draft as the person sees it: top-level nodes (a map's body runs INSIDE the map,
    so it is not a node of its own), classified."""
    graph = data["current_graph"]
    specs = {s["skill_id"]: s for s in data["skill_specs"]}
    maps = {n["id"]: n for n in graph["nodes"] if n["type"] == "map"}
    bodies = {m["data"]["body"] for m in maps.values()}
    top = [n for n in graph["nodes"] if n["id"] not in bodies]
    device = [n["id"] for n in top if n["id"] in specs and device_fetch_ops(specs[n["id"]])]
    server = [n["id"] for n in top if n["id"] not in maps and n["id"] not in device]
    edges = {(e["source"], e["target"]) for e in graph["edges"]}
    return {"top": top, "maps": maps, "bodies": bodies, "device": device, "server": server,
            "edges": edges, "specs": specs}


@pytest.mark.parametrize("path", [EIGHT_STEP, WAREHOUSE], ids=["einvoice", "warehouse"])
def test_every_composed_spec_is_valid_and_the_draft_compiles(path):
    data = _compose(path)
    assert all(validate_skill_spec(s).ok for s in data["skill_specs"])
    definition = build_workflow_definition(
        data["current_graph"], data["skill_specs"], workflow_id="wf_t8", name="t8")
    assert definition["steps"]


def test_r2_eight_step_description_gives_eight_nodes_wired_correctly():
    """R-2 acceptance: 1 map wrapping a device step + 1 one-shot device step + 6 server
    nodes (merge, 2 per-source clean-ups, reconcile, report, notify), wired correctly."""
    s = _structure(_compose(EIGHT_STEP))
    assert len(s["top"]) == 8
    assert len(s["maps"]) == 1 and len(s["device"]) == 1 and len(s["server"]) == 6
    (map_id, map_node), = s["maps"].items()
    body = s["specs"][map_node["data"]["body"]]
    assert device_fetch_ops(body)[0]["params"]["access_method"] == "device_recording"
    kinds = sorted(_kind(s["specs"][n]) if n in s["specs"] else n.split("_")[0]
                   for n in s["server"])
    assert kinds == ["merge", "notify", "reconcile", "report", "transform", "transform"]
    by_kind = {}
    for nid in s["server"]:
        by_kind.setdefault(_kind(s["specs"][nid]) if nid in s["specs"] else "notify",
                           []).append(nid)
    merge = by_kind["merge"][0]
    reconcile, report, notify = by_kind["reconcile"][0], by_kind["report"][0], by_kind["notify"][0]
    single = s["device"][0]
    prep_map = next(t for (src, t) in s["edges"] if src == merge)
    prep_single = next(t for (src, t) in s["edges"] if src == single)
    assert {prep_map, prep_single} == set(by_kind["transform"])
    assert {(map_id, merge), (prep_map, reconcile), (prep_single, reconcile),
            (reconcile, report), (report, notify)} <= s["edges"]
    # the map feeds ONLY its merge (plus the containment edge the compiler drops)
    assert {t for (src, t) in s["edges"] if src == map_id} == {merge, body["skill_id"]}
    # reconcile compares the two PREPARED branches, merge reads the body output by name
    params = s["specs"][reconcile]["operations"][0]["params"]
    assert {params["left_ref"], params["right_ref"]} == {
        s["specs"][prep_map]["outputs"][0]["name"], s["specs"][prep_single]["outputs"][0]["name"]}
    merge_op = s["specs"][merge]["operations"][0]
    assert merge_op["input_ref"] == body["outputs"][0]["name"]
    assert merge_op["params"]["on_missing_part"] == "fail"


def test_the_map_compiles_to_the_s1c_shape_and_expands_from_the_proposed_list():
    data = _compose(EIGHT_STEP)
    s = _structure(data)
    (map_id, map_node), = s["maps"].items()
    definition = build_workflow_definition(
        data["current_graph"], data["skill_specs"], workflow_id="wf_t8", name="t8")
    steps = {st["id"]: st for st in definition["steps"]}
    step = steps[map_id]
    assert step["kind"] == "map" and step["type"] == "noop"
    assert step["map"]["concurrency"] == 1 and step["map"]["collect"] == "list"
    assert step["map"]["body"]["device"]["inputs"]["recording_id"].startswith("rec_pending_")
    merge_id = next(t for (src, t) in s["edges"] if src == map_id and t != map_node["data"]["body"])
    out = step["map"]["outputs"][0]
    assert steps[merge_id]["inputs"][out] == "${" + map_id + "." + out + "}"
    # The one-shot device step runs in the person's own Chrome profile (R-20a).
    single = steps[f"{s['device'][0]}__device"]
    assert single["inputs"]["profile"] == {"mode": "default", "key": None, "label": None}
    # The proposed list is data: rows as the param-set PUT body, keyed by the iterate param.
    card = next(c for c in data["skills"] if c["id"] == map_node["data"]["body"])
    proposal = card["config_draft"]["param_set_proposal"]
    assert proposal["map_step_id"] == map_id and len(proposal["rows"]) == 3
    rows = [{**r, "row_key": f"wpr_{i:016x}"} for i, r in enumerate(proposal["rows"])]
    expanded, _ = map_step.expand_steps(
        copy.deepcopy(definition["steps"]),
        {map_id: {"param_set_id": "wps_00000000000000aa", "rows": rows,
                  "login_policy": proposal["login_policy"]}},
        tenant_id="t_t8", workflow_id="wf_t8")
    children = [st for st in expanded if st.get("map_of") == map_id
                and st.get("activity") == "edge_dispatch"]
    assert len(children) == 3
    assert [c["inputs"]["dynamic_params"]["ma_chi_nhanh"] for c in children] == [
        "SYN-CN-A", "SYN-CN-B", "SYN-CN-C"]
    merge = next(st for st in expanded if st["id"] == merge_id)
    assert merge["config"]["skill_spec"]["operations"][0]["params"]["expected_parts"] == 3


def test_notify_carries_its_spec_and_compiles_to_the_sender_not_noop():
    data = _compose(EIGHT_STEP)
    node = next(n for n in data["current_graph"]["nodes"] if n["type"] == "notify")
    assert node["data"]["config"] == {"channel": "fptchat", "recipients": ["owner"]}
    card = next(c for c in data["skills"] if c["skill_type"] == "notify")
    assert card["config_draft"] == {"channel": "fptchat", "recipients": ["owner"]}
    definition = build_workflow_definition(
        data["current_graph"], data["skill_specs"], workflow_id="wf_t8", name="t8")
    step = next(st for st in definition["steps"] if st["id"] == node["id"])
    assert step["activity"] == "notify_send" and step["config"]["channel"] == "fptchat"


def test_second_domain_has_the_same_structure():
    """``generic_warehouse``: same skeleton from a non-finance description — the composer
    knows nothing about the domain (rules §3)."""
    s = _structure(_compose(WAREHOUSE))
    assert len(s["maps"]) == 1 and len(s["device"]) == 1
    kinds = [_kind(s["specs"][n]) for n in s["server"] if n in s["specs"]]
    assert kinds.count("merge") == 1 and kinds.count("reconcile") == 1
    # one cleaning step per stream (spec D-2; S3-M), then the reconcile; the map branch's
    # "cộng theo kho và mã hàng" rule (group-by + sum, golden round 2 F2) is built, not asked
    assert kinds.count("report") == 1 and kinds.count("transform") == 2
    (map_id, _), = s["maps"].items()
    merge = next(t for (src, t) in s["edges"] if src == map_id and t not in s["bodies"])
    clean = next(t for (src, t) in s["edges"] if src == merge)
    ops = s["specs"][clean]["operations"]
    assert [o["kind"] for o in ops] == ["transform", "aggregate"]
    assert ops[0]["params"]["rules"][0]["type"] == "keep_rows"
    assert ops[1]["params"]["group_by"] == ["Mã kho", "Mã hàng"]
    assert _kind(s["specs"][next(t for (src, t) in s["edges"] if src == clean)]) == "reconcile"
    asked = _compose(WAREHOUSE)["rule_questions"]
    assert [q["op_index"] for q in asked if q.get("reason") == "rule_not_executable"] == []


def test_typed_param_proposals_pass_the_one_validator():
    """R-5 / Q2: a from–to date pair ⇒ ``date`` + ``relative`` last month; the iterate key
    ⇒ ``enum`` in ``iterate`` mode with the items; each valid once bound to a step."""
    data = _compose(EIGHT_STEP)
    cards = {c["id"]: c for c in data["skills"]}
    map_card = next(c for c in cards.values() if "param_set_proposal" in c["config_draft"])
    params = {p["key"]: p for p in map_card["config_draft"]["param_proposals"]}
    assert params["ma_chi_nhanh"]["type"] == "enum" and params["ma_chi_nhanh"]["mode"] == "iterate"
    assert params["ma_chi_nhanh"]["enum_values"] == ["SYN-CN-A", "SYN-CN-B", "SYN-CN-C"]
    assert params["date_from"]["default"] == {"relative": LAST_MONTH_START}
    assert params["date_to"]["default"] == {"relative": LAST_MONTH_END}
    assert params["date_from"]["type"] == "date" and params["date_from"]["format"] == "dd/MM/yyyy"
    # the one-shot step names no range marker: the documented keys still give last month
    single = next(c for c in cards.values() if c["config_draft"].get("param_proposals")
                  and "param_set_proposal" not in c["config_draft"])
    single_params = {p["key"]: p for p in single["config_draft"]["param_proposals"]}
    assert single_params["date_to"]["mode"] == "relative"
    bound = [{**p, "bind": {"step_seq": i, "field": "value"}, "check": None}
             for i, p in enumerate(params.values())]
    validate_schema({"schema_version": 2, "expectations": None, "params": bound})


def test_iterate_is_repaired_never_guessed():
    ds = {"access_method": "device_recording", "iterate": {
        "key": "Mã kho", "values": [{"label": "Kho Bắc", "value": "A"}, {"value": "A"},
                                    {"value": " "}, "B"]}}
    it = iterate_of(ds)
    assert it["key"] == "ma_kho" and [r["value"] for r in it["rows"]] == ["A", "B"]
    assert iterate_of({**ds, "iterate": {"key": "!!!", "values": ["A"]}}) is None
    assert iterate_of({"access_method": "upload", "iterate": ds["iterate"]}) is None
    # an enum without values, an unknown type and a bad format are not proposals
    bad = {"params": [{"key": "x", "label": "x", "type": "enum"},
                      {"key": "y", "label": "y", "type": "money"},
                      {"key": "d", "label": "d", "type": "date", "format": "yyyy/dd/zz"}]}
    proposals = param_proposals(bad)
    assert [p["key"] for p in proposals] == ["d"] and proposals[0]["format"] is None


def test_applies_to_an_unknown_source_is_asked_not_placed():
    """R-9: a rule nothing places (no column evidence, a hint naming no stream, sketched
    before the fan-in) is asked back — never silently run on the joined data."""
    analysis = {"detailed_operations": [
        {"kind": "transform", "applies_to": "Nguồn không có", "description": "lọc"},
        {"kind": "transform", "applies_to": "Nguồn A"},
        {"kind": "reconcile", "applies_to": "Nguồn A"}]}
    placed = place_ops(analysis, [Stream("Nguồn A", aliases=["Nguồn A"]),
                                  Stream("Nguồn B", aliases=["Nguồn B"])])
    assert [i for i, _ in placed.on_stream["Nguồn A"]] == [1]
    assert [op["kind"] for op in placed.main_ops] == ["reconcile"]
    assert [(q["op_index"], q["reason"]) for q in placed.questions] == [(0, "no_evidence")]
    one = place_ops({"detailed_operations": [{"kind": "transform"}]}, [Stream("A")])
    assert [op["kind"] for op in one.main_ops] == ["transform"] and not one.questions
