"""R4b — the op-graph normal form (spec teach-recorded-workflow-e2e D-2, rules §3).

One preparation skill per stream segment, decided ONCE over the composed graph
(``_chain_normal_form.canonical_op_graph``): consecutive same-type, deterministic,
single-input preparation skills fuse; nothing fuses across a fan-in, a device/fetch
step, a detect / reconcile / report / governance node, a skill-type change, or a link
that is not exclusive. Generic sales / cash words only.
"""
from __future__ import annotations

import copy
import json

from services.runtime.ai._chain_normal_form import canonical_op_graph, is_preparation_skill
from services.runtime.ai.team_compose import compose_team_from_analysis


# ── helpers: a minimal composed graph ────────────────────────────────────────────────

def _skill(sid: str, stype: str, kind: str, inputs: list[str], *, n_ops: int = 1) -> dict:
    ops = []
    for i in range(n_ops):
        ops.append({"id": f"op_{sid}_{i}", "kind": kind, "params": {"i": i},
                    "input_ref": inputs[0] if i == 0 and len(inputs) == 1 else
                    (list(inputs) if i == 0 else f"op_{sid}_{i - 1}")})
    return {"skill_id": sid, "name": sid, "skill_type": stype, "mission": f"m-{sid}",
            "inputs": [{"name": r, "type": "table", "source": "skill"} for r in inputs],
            "outputs": [{"name": f"{sid}_out", "type": "table"}], "operations": ops,
            "acceptance_criteria": [], "version": 1}


def _node(sid: str, ntype: str = "transform") -> dict:
    return {"id": sid, "type": ntype, "data": {"label": sid, "desc": f"d-{sid}"}}


def _graph(chain: list[tuple[str, str, str]], *, head: str = "src") -> tuple[list, list, list]:
    """A linear graph ``head → chain[0] → chain[1] …``; each item (id, skill_type, kind)."""
    specs = [_skill(head, "fetch", "fetch", ["in"])]
    nodes = [_node(head, "fetch")]
    edges = []
    prev = head
    for sid, stype, kind in chain:
        specs.append(_skill(sid, stype, kind, [f"{prev}_out"]))
        nodes.append(_node(sid))
        edges.append({"source": prev, "target": sid})
        prev = sid
    specs.append(_skill("rep", "report", "report", [f"{prev}_out"]))
    nodes.append(_node("rep", "report"))
    edges.append({"source": prev, "target": "rep"})
    return specs, nodes, edges


def _ids(specs: list[dict]) -> list[str]:
    return [s["skill_id"] for s in specs]


# ── the pass ─────────────────────────────────────────────────────────────────────────

def test_run_of_same_type_preparation_skills_is_one_skill_in_op_order():
    specs, nodes, edges = _graph([("a", "transform", "transform"),
                                  ("b", "transform", "aggregate"),
                                  ("c", "transform", "derive_column")])
    s2, n2, e2 = canonical_op_graph(specs, nodes, edges)
    assert _ids(s2) == ["src", "a", "rep"]
    fused = s2[1]
    assert [op["id"] for op in fused["operations"]] == ["op_a_0", "op_b_0", "op_c_0"]
    # chained op → op by input_ref = previous op id (the interpreter's contract)
    assert [op["input_ref"] for op in fused["operations"]] == ["src_out", "op_a_0", "op_b_0"]
    assert fused["outputs"][0]["name"] == "a_out"
    assert fused["mission"] == "m-a; m-b; m-c"
    assert [n["id"] for n in n2] == ["src", "a", "rep"]
    assert n2[1]["data"]["desc"] == "d-a; d-b; d-c"
    # the consumer reads the fused skill's output, wired from it
    assert s2[2]["inputs"][0]["name"] == "a_out" and s2[2]["operations"][0]["input_ref"] == "a_out"
    assert [(e["source"], e["target"]) for e in e2] == [("src", "a"), ("a", "rep")]


def test_normal_form_is_idempotent_and_does_not_mutate_its_input():
    specs, nodes, edges = _graph([("a", "transform", "transform"),
                                  ("b", "transform", "transform"),
                                  ("d", "detect", "detect"),
                                  ("e", "transform", "transform"),
                                  ("f", "transform", "aggregate")])
    before = json.dumps([specs, nodes, edges], sort_keys=True)
    once = canonical_op_graph(specs, nodes, edges)
    assert json.dumps([specs, nodes, edges], sort_keys=True) == before
    twice = canonical_op_graph(*copy.deepcopy(once))
    assert json.dumps(twice, sort_keys=True) == json.dumps(once, sort_keys=True)
    assert _ids(once[0]) == ["src", "a", "d", "e", "rep"]


def test_never_fuses_across_a_different_skill_kind():
    # detect (assess) and reconcile break the run; the transforms on each side stay apart
    for middle in (("d", "detect", "detect"), ("r", "reconcile", "reconcile")):
        specs, nodes, edges = _graph([("a", "transform", "transform"), middle,
                                      ("b", "transform", "transform")])
        s2, _, _ = canonical_op_graph(specs, nodes, edges)
        assert _ids(s2) == ["src", "a", middle[0], "b", "rep"], middle


def test_never_fuses_a_fan_in_op_or_a_device_step():
    # a merge is a transform-type skill but a fan-in kind — never part of a run
    specs, nodes, edges = _graph([("m", "transform", "merge"), ("a", "transform", "transform")])
    assert _ids(canonical_op_graph(specs, nodes, edges)[0]) == ["src", "m", "a", "rep"]
    specs, nodes, edges = _graph([("a", "transform", "transform"), ("m", "transform", "merge")])
    assert _ids(canonical_op_graph(specs, nodes, edges)[0]) == ["src", "a", "m", "rep"]
    # a device / fetch step between two cleaning steps is never crossed
    specs, nodes, edges = _graph([("a", "transform", "transform"), ("dev", "fetch", "fetch"),
                                  ("b", "transform", "transform")])
    assert _ids(canonical_op_graph(specs, nodes, edges)[0]) == ["src", "a", "dev", "b", "rep"]


def test_registry_facets_decide_what_is_a_preparation_skill():
    assert is_preparation_skill(_skill("a", "transform", "aggregate", ["x"]))
    assert not is_preparation_skill(_skill("a", "transform", "merge", ["x"]))
    assert not is_preparation_skill(_skill("a", "detect", "detect", ["x"]))
    assert not is_preparation_skill(_skill("a", "report", "report", ["x"]))
    # mapping is category transform but not deterministic
    assert not is_preparation_skill(_skill("a", "mapping", "transform", ["x"]))
    # an op outside the type's op family, or an unknown type, is not fused
    assert not is_preparation_skill(_skill("a", "transform", "reconcile", ["x"]))
    assert not is_preparation_skill(_skill("a", "no_such_type", "transform", ["x"]))


def test_never_fuses_a_link_that_is_not_exclusive():
    # the first step also feeds a second consumer → kept apart
    specs, nodes, edges = _graph([("a", "transform", "transform"), ("b", "transform", "transform")])
    specs.append(_skill("side", "report", "report", ["a_out"]))
    nodes.append(_node("side", "report"))
    edges.append({"source": "a", "target": "side"})
    assert "b" in _ids(canonical_op_graph(specs, nodes, edges)[0])
    # the second step also reads another producer → kept apart
    specs, nodes, edges = _graph([("a", "transform", "transform"), ("b", "transform", "transform")])
    specs.append(_skill("other", "fetch", "fetch", ["in2"]))
    nodes.append(_node("other", "fetch"))
    edges.append({"source": "other", "target": "b"})
    b = next(s for s in specs if s["skill_id"] == "b")
    b["inputs"].append({"name": "other_out", "type": "table", "source": "skill"})
    assert "b" in _ids(canonical_op_graph(specs, nodes, edges)[0])


def test_governance_nodes_without_a_spec_end_a_run():
    specs, nodes, edges = _graph([("a", "transform", "transform")])
    nodes.append(_node("gate_0_approval", "approval"))
    edges.append({"source": "rep", "target": "gate_0_approval"})
    s2, n2, e2 = canonical_op_graph(specs, nodes, edges)
    assert _ids(s2) == _ids(specs) and len(n2) == len(nodes) and len(e2) == len(edges)


# ── wired into the composer ──────────────────────────────────────────────────────────

def _two_files(ops: list[dict], *, rules: list[dict] | None = None) -> dict:
    return {
        "summary": "Đối chiếu sổ bán hàng với bảng thu tiền",
        "data_sources": [
            {"name": "Sổ bán hàng", "role": "input", "type": "file", "access_method": "upload"},
            {"name": "Bảng thu tiền", "role": "input", "type": "file", "access_method": "upload"},
            {"name": "Kết quả", "role": "output", "type": "file", "channel": "download"}],
        "detailed_operations": ops,
        "business_rules": rules or [],
        "grounding": {"version": 1, "headers": [
            {"file": "so_ban_hang.xlsx", "columns": ["Mã đơn", "Ngày bán", "Thành tiền"]},
            {"file": "bang_thu_tien.xlsx",
             "columns": ["Mã đơn", "Trạng thái phiếu", "Số tiền thu"]}]},
    }


_AMOUNT_RULE = {"id": "r1", "condition": "Số tiền hai bên khác nhau", "action": "đánh dấu lệch",
                "check": {"op": "ne", "value": 0, "column_role": "amount_diff"}}


def _composed(analysis: dict) -> tuple[dict, dict[str, dict], list[tuple[str, str]]]:
    out = compose_team_from_analysis(analysis)
    assert out["ok"], out
    data = out["data"]
    specs = {s["skill_id"]: s for s in data["skill_specs"]}
    edges = [(e["source"], e["target"]) for e in data["current_graph"]["edges"]]
    return data, specs, edges


def test_branch_cleaning_and_the_reconcile_alignment_are_one_step():
    """A stream's cleaning step followed by the reconcile's column alignment (built by a
    different loop) is ONE preparation skill — the reconcile reads its output."""
    data, specs, edges = _composed(_two_files([
        {"kind": "transform", "applies_to": "Bảng thu tiền", "description": "Chỉ giữ phiếu đã duyệt.",
         "params_sketch": {"rules": [{"type": "filter", "keep": True, "columns": ["Trạng thái phiếu"],
                                      "operator": "eq", "values": ["đã duyệt"]}]}},
        {"kind": "reconcile", "description": "Khớp theo mã đơn.", "params_sketch": {"key": "Mã đơn"}},
        {"kind": "report", "description": "Xuất kết quả", "params_sketch": {"format": "xlsx"}},
    ], rules=[_AMOUNT_RULE]))
    prep = [s for s in specs.values() if s["skill_type"] == "transform"]
    assert len(prep) == 1, [s["skill_id"] for s in prep]
    kinds = [(op["kind"], op["params"].get("rules", [{}])[0].get("type")) for op in prep[0]["operations"]]
    assert len(kinds) == 2 and kinds[1] == ("transform", "rename")
    ops = prep[0]["operations"]
    assert ops[1]["input_ref"] == ops[0]["id"]
    out_ref = prep[0]["outputs"][0]["name"]
    recon = specs["op_0_reconcile"]
    assert recon["operations"][0]["params"]["right_ref"] == out_ref
    assert out_ref in [i["name"] for i in recon["inputs"]]
    assert (prep[0]["skill_id"], "op_0_reconcile") in edges
    card_ids = [c["id"] for c in data["skills"]]
    assert card_ids.count(prep[0]["skill_id"]) == 1 and "op_0_align" not in card_ids


def test_rules_after_the_fan_in_are_one_step_but_a_detect_splits_them():
    data, specs, edges = _composed(_two_files([
        {"kind": "merge", "description": "Gộp hai file", "params_sketch": {"mode": "append"}},
        {"kind": "transform", "description": "Bỏ dòng trùng.",
         "params_sketch": {"rules": [{"type": "dedupe"}]}},
        {"kind": "transform", "description": "Đổi tên hai cột tiền.",
         "rule": {"type": "rename", "columns": ["Thành tiền", "Số tiền thu"],
                  "values": ["Tiền bán", "Tiền thu"]}},
        {"kind": "detect", "description": "Đánh dấu dòng bất thường.", "params_sketch": {}},
        {"kind": "transform", "description": "Bỏ dòng trùng theo ngày bán và trạng thái.",
         "rule": {"type": "dedupe", "columns": ["Ngày bán", "Trạng thái phiếu"]}},
        {"kind": "report", "description": "Xuất kết quả", "params_sketch": {"format": "xlsx"}},
    ]))
    assert data["rule_questions"] == []
    chain = [s for s in data["skill_specs"] if s["skill_type"] in ("transform", "detect")]
    assert [[op["kind"] for op in s["operations"]] for s in chain] == [
        ["merge"], ["transform", "transform"], ["detect"], ["transform"]]
    # wired as one line: merge → cleaning → detect → cleaning (the detect is never crossed)
    ids = [s["skill_id"] for s in chain]
    assert all((a, b) in edges for a, b in zip(ids, ids[1:]))


def test_composed_team_is_already_in_normal_form():
    """Idempotence end-to-end: the composer's output is a fixed point of the pass."""
    data, _, _ = _composed(_two_files([
        {"kind": "transform", "applies_to": "Bảng thu tiền", "description": "Chỉ giữ phiếu đã duyệt.",
         "params_sketch": {"rules": [{"type": "filter", "keep": True, "columns": ["Trạng thái phiếu"],
                                      "operator": "eq", "values": ["đã duyệt"]}]}},
        {"kind": "reconcile", "description": "Khớp theo mã đơn.", "params_sketch": {"key": "Mã đơn"}},
        {"kind": "transform", "description": "Bỏ dòng khớp.", "params_sketch": {}},
        {"kind": "aggregate", "description": "Cộng tiền lệch.", "params_sketch": {}},
    ], rules=[_AMOUNT_RULE]))
    graph = data["current_graph"]
    edges = [{"source": e["source"], "target": e["target"]} for e in graph["edges"]]
    again = canonical_op_graph(data["skill_specs"], graph["nodes"], edges)
    assert json.dumps(again[0], sort_keys=True) == json.dumps(data["skill_specs"], sort_keys=True)
    assert len(again[1]) == len(graph["nodes"]) and len(again[2]) == len(edges)
