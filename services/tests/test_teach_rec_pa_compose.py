"""Review patch PA (composer area) — the COMPOSER: structure decides, never word or name
shapes; a write keeps its approval; what the data cannot decide is asked (spec
``teach-recorded-workflow-e2e`` R-2 / R-5 / R-9, D-2; review Pass 1 CMP-* + final-measure
regression S).

Synthetic, generic analyses (warehouse / HR / sales words); pure tests — no network, no
model. Each test is red when the named fix is reverted:

* CMP-1 — ``is_notify_action`` (structural) + ``_mcp_compose`` ``write_target`` question:
          a recorded form submit stays a write behind its approval; a tool-less write is
          asked, its approval kept;
* CMP-2 — ``_column_ownership._key_rule_of`` / ``_with_key_rules`` + ``team_compose``: only
          an executable key normalisation folds, and it reaches ``params.key_normalize``;
* CMP-3 — ``_device_map._group_of`` / ``_plain_group_key``: no fold on name shape;
* CMP-5 — ``regate_rule_ops`` created columns: a rule on a derived column is kept;
* CMP-15 — ``_chain_normal_form._replace_ref``: only input references are rewritten;
* CMP-18 — ``_compose_sources``: one ``op_index`` numbering base;
* S     — ``_sample_sources.fold_sample_sources``: a pasted sample is not a source;
* date sides — ``_device_map.param_proposals``: an end date never defaults to the start.
"""
from __future__ import annotations

from services.runtime.ai._chain_normal_form import _replace_ref
from services.runtime.ai._device_map import fold_iterate_groups, param_proposals
from services.runtime.ai._op_grounding import regate_rule_ops
from services.runtime.ai._sample_sources import fold_sample_sources
from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.team_compose import compose_team_from_analysis

GROUNDED = {"version": 1, "period": None}
OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _dev(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy", **extra}


def _upload(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "upload",
            "description": f"File {name}", **extra}


def _analysis(sources: list[dict], ops: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kho",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops, **extra}


def _compose(analysis: dict, samples=None) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử", samples=samples)
    assert result["ok"], result
    return result["data"]


def _types(data: dict) -> list[str]:
    return [n["type"] for n in data["current_graph"]["nodes"]]


READ = [{"kind": "fetch", "description": "tải"}, {"kind": "report", "description": "xuất"}]


# ── CMP-1: a write is never rewritten into a message; its approval stays ────


def test_a_recorded_form_submit_naming_a_message_stays_a_write_behind_approval():
    say = "Nộp thông báo phát hành trên cổng"
    data = _compose(_analysis([_dev("Đơn")], READ, grounding=GROUNDED, system_actions=[
        {"access_method": "device_recording", "name": "Cổng", "description": say}]))
    types = _types(data)
    assert "action" in types and "approval" in types and "notify" not in types
    action = next(n["id"] for n in data["current_graph"]["nodes"] if n["type"] == "action")
    assert {"gate_0_approval"} == {e["source"] for e in data["current_graph"]["edges"]
                                   if e["target"] == action}          # behind its approval


def test_a_tool_less_write_is_asked_and_its_approval_kept():
    gate = {"role": "trưởng kho", "trigger": "x", "required_action": "duyệt"}
    data = _compose(_analysis([_dev("Đơn")], READ, grounding=GROUNDED, human_gates=[gate],
                              system_actions=[{"description": "cập nhật trạng thái đơn"}]))
    assert "action" not in _types(data) and "approval" in _types(data)
    [q] = [q for q in data["rule_questions"] if q["kind"] == "write_target"]
    assert q["reason"] == "tool_missing" and "cập nhật trạng thái đơn" in q["question"]


# ── CMP-2: only an executable key normalisation folds into the reconcile ────


def _key_case(values: list[str]) -> dict:
    rule = {"kind": "transform", "applies_to": "Cổng đối tác", "quote": "chuẩn hoá mã",
            "description": "Chuẩn hoá Mã NV trước khi so.",
            "rule": {"type": "normalize", "columns": ["Mã NV"], "values": values}}
    return _analysis([_dev("Cổng đối tác"), _upload("Danh sách nội bộ")], [
        rule, {"kind": "reconcile", "description": "Khớp theo Mã NV.",
               "params_sketch": {"key": "Mã NV"}},
        {"kind": "report", "description": "Xuất file."}])


INTERNAL = UploadedSample("s1", "danh_sach_noi_bo.xlsx", ("Mã NV", "Họ tên"))


def test_an_executable_key_normalisation_reaches_the_reconcile_params():
    data = _compose(_key_case(["strip_apostrophe"]), samples=[INTERNAL])
    assert "transform" not in _types(data)
    rec = next(s for s in data["skill_specs"] if s["skill_type"] == "reconcile")
    assert "strip_apostrophe" in rec["operations"][0]["params"]["key_normalize"]


def test_a_key_rule_the_executor_cannot_run_is_asked_not_folded_into_wording():
    for values in (["bỏ tiền tố NV-"], []):
        data = _compose(_key_case(values), samples=[INTERNAL])
        rec = next(s for s in data["skill_specs"] if s["skill_type"] == "reconcile")
        assert "Chuẩn hoá khoá khi so" not in rec["mission"]
        assert "transform" not in _types(data)             # no step that does something else
        [q] = [q for q in data["rule_questions"] if q["reason"] == "key_rule_unmapped"]
        assert q["op_index"] == 0 and "bỏ khoảng trắng hai đầu" in q["question"]


# ── CMP-3: name shape is no evidence of one recording ───────────────────────


def test_sources_that_only_look_alike_stay_separate_steps():
    banks = [_dev("Sao kê ngân hàng A", params=[{"key": "tk", "label": "TK", "type": "text"}]),
             _dev("Sao kê ngân hàng B", params=[{"key": "tk", "label": "TK", "type": "text"}])]
    assert len(fold_iterate_groups(banks, plain=True)) == 2
    data = _compose(_analysis(banks, [{"kind": "reconcile", "description": "đối chiếu"}],
                              grounding=GROUNDED))
    assert _types(data).count("map") == 0


def test_a_declared_group_without_item_values_asks_for_them_never_reads_names():
    group = [_dev(f"Sao kê {i}", recording_group="ib") for i in ("A", "B")]
    [folded] = fold_iterate_groups(group, plain=True)
    assert folded["iterate"]["values"] == []                       # the person fills the list


# ── CMP-5: a rule on a column an earlier op creates is not re-held ──────────


def test_a_rule_on_a_derived_column_survives_the_sample_regate():
    ops = [{"kind": "transform", "quote": "tính chênh lệch", "description": "tính",
            "grounded": True, "params_sketch": {"rules": [
                {"type": "derive", "values": ["Thực tế - Kế hoạch"], "as": "Chênh lệch"}]}},
           {"kind": "transform", "quote": "lọc chênh lệch lớn hơn 0", "description": "lọc",
            "grounded": True, "rule": {"type": "filter", "columns": ["Chênh lệch"],
                                       "operator": "gt", "values": ["0"]}}]
    analysis = {"detailed_operations": ops, "grounding": {"ops": {"version": 1}}}
    out = regate_rule_ops(analysis, headers=["Thực tế", "Kế hoạch"])
    assert [o["grounded"] for o in out["detailed_operations"]] == [True, True]
    lone = regate_rule_ops({**analysis, "detailed_operations": ops[1:]},
                           headers=["Thực tế", "Kế hoạch"])
    assert lone["detailed_operations"][0]["grounded"] is False      # still checked


# ── CMP-15: fusion rewrites input references only ───────────────────────────


def test_fusion_rewrites_only_input_references():
    spec = {"inputs": [{"name": "b_out"}], "mission": "b_out",
            "operations": [{"id": "o", "input_ref": "b_out",
                            "params": {"left_ref": "b_out", "right_ref": "x", "label": "b_out"}}]}
    out = _replace_ref(spec, "b_out", "a_out")
    assert out["inputs"] == [{"name": "a_out"}] and out["mission"] == "b_out"
    op = out["operations"][0]
    assert op["input_ref"] == "a_out" and op["params"] == {
        "left_ref": "a_out", "right_ref": "x", "label": "b_out"}


# ── CMP-18: one op_index numbering base ─────────────────────────────────────


def test_rule_questions_number_ops_as_the_analysis_does():
    ops = [{"kind": "transform", "description": "lọc khách quan trọng",
            "open_question": "Khách quan trọng là gì?"},
           {"kind": "transform", "description": "lọc dòng lạ"},
           {"kind": "reconcile", "description": "đối chiếu"}]
    data = _compose(_analysis([_upload("Kho A"), _upload("Kho B")], ops, grounding=GROUNDED))
    assert sorted(q["op_index"] for q in data["rule_questions"]) == [0, 1]


# ── S: a pasted sample header is columns of a declared source, not a source ──


def _sample_case(**header) -> dict:
    return _analysis(
        [_dev("Trang quản trị bán hàng"),
         _upload("File mẫu don_hang_web.csv", description="File mẫu để tham chiếu cấu trúc")],
        [{"kind": "fetch", "description": "xuất đơn"},
         {"kind": "transform", "applies_to": "File mẫu don_hang_web.csv",
          "description": "lọc đơn chưa giao"},
         {"kind": "report", "description": "xuất file"}],
        grounding={**GROUNDED, "headers": [{"file": "don_hang_web.csv",
                                            "columns": ["Mã đơn", "Trạng thái giao"],
                                            **header}]})


def test_a_sample_file_is_folded_into_the_declared_source_and_asked():
    folded, questions = fold_sample_sources(_sample_case())
    inputs = [d for d in folded["data_sources"] if d.get("role") != "output"]
    assert [d["name"] for d in inputs] == ["Trang quản trị bán hàng"]
    assert inputs[0]["columns"] == ["Mã đơn", "Trạng thái giao"]
    assert [q["kind"] for q in questions] == ["sample_source"]
    data = _compose(_sample_case())
    assert "merge" not in " ".join(s["skill_id"] for s in data["skill_specs"])
    assert _types(data).count("fetch") == 1
    assert any(q["kind"] == "sample_source" for q in data["rule_questions"])


def test_a_file_the_person_named_or_a_second_side_of_a_comparison_stays_a_source():
    named, q1 = fold_sample_sources(_sample_case(instructed=True))
    assert len([d for d in named["data_sources"] if d.get("role") != "output"]) == 2 and not q1
    compare = _sample_case()
    compare["detailed_operations"].insert(1, {"kind": "reconcile", "description": "đối chiếu"})
    kept, q2 = fold_sample_sources(compare)
    assert len([d for d in kept["data_sources"] if d.get("role") != "output"]) == 2 and not q2


# ── date sides: which date is the start is the person's to say ─────────────


def test_an_end_date_never_defaults_to_the_period_start():
    period = {"phrase": "tháng trước", "start": "M-1:SOM", "end": "M-1:EOM"}
    two = _dev("Đơn", params=[{"key": "tu_ngay", "label": "Từ ngày", "type": "date"},
                              {"key": "den_ngay", "label": "Đến ngày", "type": "date"}])
    assert [p["default"] for p in param_proposals(two, None, period)] == [
        {"relative": "M-1:SOM"}, {"relative": "M-1:EOM"}]                 # a from–to pair
    three = _dev("Đơn", params=[{"key": f"d{i}", "type": "date"} for i in range(3)])
    assert all(p["default"] is None for p in param_proposals(three, None, period))
    marked = _dev("Đơn", params=[{"key": "tu_ngay", "type": "date", "range": "start"},
                                 {"key": "den_ngay", "type": "date", "range": "end"}])
    assert [p["default"] for p in param_proposals(marked, None, period)] == [
        {"relative": "M-1:SOM"}, {"relative": "M-1:EOM"}]
    one = _dev("Đơn", params=[{"key": "thang", "type": "date"}])
    assert param_proposals(one, None, period)[0]["default"] == {"relative": "M-1:SOM"}
