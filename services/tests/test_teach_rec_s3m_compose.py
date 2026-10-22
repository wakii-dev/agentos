"""Stage 3 · S3-M — composer gaps found by the independent teach-compose golden (T-12),
fixed at the generic tier (spec ``teach-recorded-workflow-e2e`` R-2 / R-5 / R-9 / R-15,
D-2 / D-3). Synthetic, generic analyses (warehouse / HR / sales words, no tax shape);
pure tests — no network, no model.

Red when removed (each verified by reverting the named fix):
* ``work_chain._normalize_analysis_kinds`` one-stream fan-in drop → a map + an analysis
  ``merge`` composes TWO merge nodes;
* … merge-to-head → a transform sketched before the merge reads source 0 and the build
  refuses (orphan source);
* … "default chain only when nothing was sketched" → transform + detect are invented;
* ``_analysis_grounding.notify_request`` / ``requested_gates`` → an unrequested notify /
  approval appears on a grounded read-only analysis;
* ``fold_notify_actions`` → an action restating the requested notify becomes an action node
  behind an approval (a recorded form submit always stays a write — review CMP-1);
* ``_compose_sources.hold_open_questions`` → a vague rule becomes a transform op;
* ``_device_map`` period proposals → no relative date proposal for "tháng trước";
* ``fold_iterate_groups`` → three grouped iterate sources compose three maps;
* (round 2) the positional prep rule was REPLACED by data-flow placement
  (``_column_ownership``, tests in ``test_teach_rec_r2x_placement.py``): a rule with no
  column evidence and no hint before the fan-in is asked, not inherited from a fetch.
"""
from __future__ import annotations

import copy

from services.runtime.ai._analysis_grounding import (
    ground_analysis,
    is_grounded,
    quote_in_text,
)
from services.runtime.ai._column_ownership import Stream, place_ops
from services.runtime.ai._device_map import fold_iterate_groups, iterate_of, param_proposals
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.ai.work_chain import analysis_to_chain

GROUNDED = {"version": 1, "period": None}


def _dev(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy", **extra}


def _upload(name: str) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "upload",
            "description": f"File {name}"}


OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _analysis(sources: list[dict], ops: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kho",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops, **extra}


def _compose(analysis: dict) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    return result["data"]


def _types(data: dict) -> list[str]:
    return [n["type"] for n in data["current_graph"]["nodes"]]


def _ids(data: dict) -> set[str]:
    return {n["id"] for n in data["current_graph"]["nodes"]}


ITER = {"key": "warehouse_code", "label": "Kho",
        "values": [{"label": "Kho A", "value": "A"}, {"label": "Kho B", "value": "B"}]}


# ── Orchestration: the canonical chain ──────────────────────────────────────


def test_one_stream_drops_the_analysis_merge_after_a_map():
    analysis = _analysis([_dev("Tồn kho", iterate=ITER)],
                         [{"kind": "fetch", "description": "tải"},
                          {"kind": "merge", "description": "gộp các file"},
                          {"kind": "transform", "description": "bỏ hàng ngừng bán"},
                          {"kind": "report", "description": "xuất"}])
    data = _compose(analysis)
    merges = [s["skill_id"] for s in data["skill_specs"]
              if (s.get("operations") or [{}])[0].get("kind") == "merge"]
    assert len(merges) == 1  # only the map's own collector
    assert [o.kind for o in analysis_to_chain(analysis, n_sources=1).ops] == ["transform"]


def test_merge_heads_the_chain_so_no_source_is_orphaned():
    analysis = _analysis([_dev("Danh sách nhân sự"), _upload("Danh sách nội bộ")],
                         [{"kind": "fetch", "description": "tải"},
                          {"kind": "transform", "description": "chuẩn hoá"},
                          {"kind": "merge", "description": "ghép hai danh sách"},
                          {"kind": "report", "description": "xuất"}])
    kinds = [o.kind for o in analysis_to_chain(analysis, n_sources=2).ops]
    assert kinds[0] == "merge"
    data = _compose(analysis)  # build refused (ORPHAN_NODE) before the fix
    assert "danh_sach_noi_bo" in {e["source"] for e in data["current_graph"]["edges"]}


def test_sketched_ops_without_a_rule_compose_no_invented_chain():
    analysis = _analysis([_dev("Báo cáo đơn")],
                         [{"kind": "fetch", "description": "tải"},
                          {"kind": "report", "description": "xuất"}])
    data = _compose(analysis)
    assert not {"transform", "detect"} & set(_types(data))
    report = next(n["id"] for n in data["current_graph"]["nodes"] if n["type"] == "report")
    feeding = {e["source"] for e in data["current_graph"]["edges"] if e["target"] == report}
    assert feeding and feeding <= {n["id"] for n in data["current_graph"]["nodes"]
                                   if n["type"] == "fetch"}  # reads the device step as is
    # Legacy floor kept: an analysis that sketched NOTHING still gets a default chain.
    assert analysis_to_chain({"detailed_operations": []}, n_sources=1).ops


def test_applies_to_naming_the_sample_file_resolves_to_its_source():
    streams = [Stream(n, aliases=[n]) for n in ("Xuất tồn kho từ phần mềm kho", "Sổ kho từ ERP")]
    analysis = {"detailed_operations": [
        {"kind": "transform", "applies_to": "so_kho_erp.csv", "description": "đổi tên cột"},
        {"kind": "transform", "applies_to": "kho.csv", "description": "mơ hồ"},
        {"kind": "reconcile", "description": "đối chiếu"}]}
    placed = place_ops(analysis, streams)
    assert list(placed.on_stream) == ["Sổ kho từ ERP"]  # 3 shared words
    # "kho.csv" names nothing and no column says where it runs: asked, not placed.
    assert [q["op_index"] for q in placed.questions] == [1]
    assert [d["kind"] for d in placed.main_ops] == ["reconcile"]


def test_a_rule_after_a_fetch_is_not_inherited_from_its_position():
    streams = [Stream(n, aliases=[n]) for n in ("Tồn kho", "Sổ kho")]
    analysis = {"detailed_operations": [
        {"kind": "fetch", "applies_to": "Tồn kho"},
        {"kind": "transform", "description": "bỏ dòng trống"},
        {"kind": "fetch", "applies_to": "Sổ kho"},
        {"kind": "reconcile", "description": "đối chiếu"},
        {"kind": "transform", "description": "sau khi đối chiếu"}]}
    placed = place_ops(analysis, streams)
    assert not placed.on_stream
    assert [q["op_index"] for q in placed.questions] == [1]
    assert [d["kind"] for d in placed.main_ops] == ["fetch", "fetch", "reconcile", "transform"]


# ── Governance: only requested steps ────────────────────────────────────────


def _read_only(**extra) -> dict:
    return _analysis([_dev("Báo cáo đơn")],
                     [{"kind": "fetch", "description": "tải"},
                      {"kind": "transform", "description": "lọc đơn quá hạn",
                       "params_sketch": {"rules": [{"type": "filter", "keep": True, "column": "Ngày"}]}},
                      {"kind": "report", "description": "xuất"}], **extra)


def test_grounded_read_only_analysis_gets_no_unrequested_notify_or_approval():
    analysis = _read_only(grounding=GROUNDED,
                          human_gates=[{"role": "quản lý", "trigger": "x",
                                        "required_action": "duyệt"}])
    types = _types(_compose(analysis))
    assert "notify" not in types and "approval" not in types


def test_requested_notify_and_quoted_approval_are_composed():
    analysis = _read_only(grounding=GROUNDED,
                          notify={"requested": True, "quote": "nhắn tôi",
                                  "recipients": ["lead@example.test"]},
                          human_gates=[{"role": "trưởng kho", "trigger": "x",
                                        "required_action": "duyệt", "quote": "trưởng kho duyệt"}])
    data = _compose(analysis)
    assert {"notify", "approval"} <= set(_types(data))
    card = next(c for c in data["skills"] if c["skill_type"] == "notify")
    assert card["config_draft"]["channel"] == "fptchat"
    assert card["config_draft"]["extra_recipients_proposed"] == ["lead@example.test"]


def test_legacy_analysis_keeps_the_historic_owner_notify():
    analysis = _read_only()  # no grounding stamp (a fixture double / an old session)
    assert not is_grounded(analysis)
    assert "notify" in _types(_compose(analysis))


def test_a_message_action_is_the_notify_step_not_a_write():
    """Review CMP-1 (updated): only an action that RESTATES the requested notify folds —
    a recorded form submit is a write and keeps its approval whatever its words say."""
    say = "Gửi kết quả qua FPT Chat cho kho.lead@example.test"
    analysis = _read_only(grounding=GROUNDED, notify={"requested": True, "quote": say},
                          system_actions=[{"description": say}])
    data = _compose(analysis)
    types = _types(data)
    assert "action" not in types and "approval" not in types and "notify" in types
    card = next(c for c in data["skills"] if c["skill_type"] == "notify")
    assert card["config_draft"]["extra_recipients_proposed"] == ["kho.lead@example.test"]
    device = _read_only(grounding=GROUNDED, notify={"requested": True, "quote": say},
                        system_actions=[{"access_method": "device_recording",
                                         "name": "Gửi FPT Chat", "description": say}])
    assert {"action", "approval", "notify"} <= set(_types(_compose(device)))


# ── Context / Validation: the analyzer boundary ─────────────────────────────


TEXT = ("Đầu tháng em vào trang quản trị đã đăng nhập sẵn, tải danh sách đơn tháng trước, "
        "lọc đơn quá hạn rồi nhắn kết quả cho em qua FPT Chat.")


def test_ground_analysis_keeps_only_what_the_text_says():
    raw = _read_only(
        notify={"requested": True, "quote": "nhắn kết quả cho em qua FPT Chat",
                "recipients": ["invented@example.test"]},
        human_gates=[{"role": "giám đốc", "trigger": "x", "required_action": "duyệt",
                      "quote": "giám đốc phải duyệt"}])
    raw["data_sources"][0]["access_method"] = "portal"
    out, events = ground_analysis(raw, TEXT)
    assert out["notify"]["requested"] is True and out["notify"]["recipients"] == []
    assert "quote" not in out["human_gates"][0]
    assert out["data_sources"][0]["access_method"] == "device_recording"
    assert out["grounding"]["period"]["start"] == "M-1:SOM"
    assert len(events) >= 3
    plain = "Đầu tháng tải danh sách đơn tháng trước và lọc đơn quá hạn."
    hallucinated, _ = ground_analysis(
        _read_only(notify={"requested": True, "quote": "gửi email cho sếp"}), plain)
    assert hallucinated["notify"]["requested"] is False
    # Review CMP-7 (updated): no quote and no address — naming the channel somewhere in
    # the text is no evidence of THIS request; it is dropped like an unquoted op.
    unquoted, _ = ground_analysis(_read_only(notify={"requested": True}), TEXT)
    assert unquoted["notify"]["requested"] is False
    assert quote_in_text("Nhắn  kết quả cho EM", TEXT)


def test_a_model_one_source_per_item_group_becomes_one_map():
    group = [_dev(f"Sao kê {i}", recording_group="bank", fixed_params={"account": a, "fmt": "x"})
             for i, a in enumerate(["01", "02", "03"])]
    grounded, _ = ground_analysis(_analysis(group, [
        {"kind": "reconcile", "description": "đối chiếu"}]), TEXT)
    sources = [d for d in grounded["data_sources"] if d.get("role") == "input"]
    assert all(d["iterate"]["key"] == "account" and "account" not in d["fixed_params"]
               for d in sources)
    data = _compose(grounded)
    assert _types(data).count("map") == 1
    # review-patch PA (CMP-3): the same iterated field is ONE download only on the same
    # written address — with no address the two maps stay two.
    same_key = [_dev(f"Kho {i}", iterate={"key": "kho", "values": [{"value": i}]}) for i in "AB"]
    assert len(fold_iterate_groups(same_key)) == 2
    at_site = [{**d, "target_url": "https://kho.example.test/ton"} for d in same_key]
    assert len(fold_iterate_groups(at_site)) == 1


def test_consecutive_rules_on_one_stream_are_one_cleaning_step():
    analysis = _analysis([_dev("Tồn kho", iterate=ITER)],
                         [{"kind": "fetch", "description": "tải"},
                          {"kind": "transform", "applies_to": "Tồn kho", "description": "bỏ ngừng bán",
                           "rule": {"type": "filter", "keep": True, "columns": ["Trạng thái"],
                                    "operator": "ne", "values": ["ngừng bán"]}},
                          {"kind": "transform", "description": "bỏ dòng trùng",
                           "rule": {"type": "dedupe"}},
                          {"kind": "transform", "description": "đổi tên Tồn thành Số lượng",
                           "rule": {"type": "rename", "columns": ["Tồn"],
                                    "values": ["Số lượng"]}},
                          {"kind": "aggregate", "description": "cộng theo mã"},
                          {"kind": "report", "description": "xuất"}])
    data = _compose(analysis)
    cleans = [s for s in data["skill_specs"] if s["skill_id"].startswith("op_")]
    assert len(cleans) == 1
    ops = cleans[0]["operations"]
    assert [o["kind"] for o in ops] == ["transform"] * 3
    # review PA P1: "cộng theo mã" names no function ⇒ asked, never a scaffold step
    assert [q["reason"] for q in data["rule_questions"]] == ["rule_not_executable"]
    assert ops[1]["input_ref"] == ops[0]["id"] and ops[2]["input_ref"] == ops[1]["id"]


def test_named_period_becomes_relative_date_proposals():
    period = {"phrase": "tháng trước", "start": "M-1:SOM", "end": "M-1:EOM"}
    plain = param_proposals(_dev("Đơn"), None, period)
    assert [(p["key"], p["mode"], p["default"]) for p in plain] == [
        ("date_from", "relative", {"relative": "M-1:SOM"}),
        ("date_to", "relative", {"relative": "M-1:EOM"})]
    single = param_proposals(_dev("Đơn", params=[{"key": "thang", "label": "Tháng",
                                                   "type": "date"}]), None, period)
    assert single[0]["mode"] == "relative" and single[0]["default"] == {"relative": "M-1:SOM"}
    assert param_proposals(_dev("Đơn")) == []  # no period named, nothing proposed


def test_grouped_iterate_sources_are_one_map():
    group = [_dev(f"Sao kê {i}", recording_group="bank", iterate={
        "key": "account", "values": [{"value": v}]}) for i, v in enumerate(["01", "02", "03"])]
    folded = fold_iterate_groups(group + [_upload("Sổ phụ")])
    assert len(folded) == 2
    assert [r["value"] for r in iterate_of(folded[0])["rows"]] == ["01", "02", "03"]
    data = _compose(_analysis(group + [_upload("Sổ phụ")],
                              [{"kind": "reconcile", "description": "đối chiếu"}]))
    assert _types(data).count("map") == 1  # the composer folds the group too
    legacy = [_dev(f"Kho {i}", recording_group="g", fixed_params={"k": str(i)}) for i in "12"]
    assert fold_iterate_groups(copy.deepcopy(legacy)) == legacy  # device_recon shape kept


# ── Validation: R-9 ask, never invent ───────────────────────────────────────


def test_a_rule_with_an_open_question_is_asked_not_composed():
    analysis = _analysis([_upload("Danh sách khách")],
                         [{"kind": "fetch", "description": "đọc"},
                          {"kind": "transform", "description": "lọc khách quan trọng",
                           "open_question": "Khách quan trọng là doanh số trên bao nhiêu?"},
                          {"kind": "report", "description": "xuất"}], grounding=GROUNDED)
    data = _compose(analysis)
    assert "transform" not in _types(data)
    assert data["rule_questions"][0]["question"].startswith("Khách quan trọng")
    assert "danh_sach_khach" in _ids(data)
