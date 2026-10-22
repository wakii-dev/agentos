"""Golden round 2 · R2-X — rules placed by DATA FLOW, per-item sources folded into one map
(spec ``teach-recorded-workflow-e2e`` R-2 / R-7 / R-9, D-2). Synthetic, generic analyses
(warehouse / HR / IT words); pure tests — no network, no model.

Red when removed (each verified by reverting the named piece):
* ``_column_ownership._by_columns`` → a rule naming only one stream's columns, sketched
  after the reconcile, runs after it;
* … the ``main`` verdict for columns spread over streams → the rule is pinned on one side;
* … the ``tie`` / ``unknown`` / ``no_evidence`` questions → the rule is placed anyway;
* ``bind_headers`` (file name ↔ stream aliases) → a device / map stream gets no header and
  the rule is asked instead of placed;
* ``_compose_sources.text_header_samples`` → headers the person wrote are ignored;
* ``stream_aliases`` folded names + per-item dedupe → a rule named after a folded member
  lands after the reconcile, or is composed once per item;
* collector merge drop → the map's own concat is counted as the fan-in;
* ``_device_map._plain_iterate`` / ``fold_iterate_groups(plain=True)`` → N device steps;
* ``_items_question`` → a map without items is silent;
* ``hold_open_questions`` ``grounded: false`` → an ungrounded rule becomes an op.
"""
from __future__ import annotations

from services.runtime.ai._column_ownership import (
    Stream,
    bind_headers,
    named_columns,
    norm,
    place_ops,
    resolve,
)
from services.runtime.ai._device_map import fold_iterate_groups
from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.team_compose import compose_team_from_analysis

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
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kiểm tra",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops, **extra}


def _compose(analysis: dict, samples=None) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử", samples=samples)
    assert result["ok"], result
    return result["data"]


def _feeds(data: dict, target_type: str) -> set[str]:
    """Node ids wired directly into the (single) node of ``target_type``."""
    nodes = data["current_graph"]["nodes"]
    target = next(n["id"] for n in nodes if n["type"] == target_type)
    return {e["source"] for e in data["current_graph"]["edges"] if e["target"] == target}


def _type_of(data: dict) -> dict[str, str]:
    return {n["id"]: n["type"] for n in data["current_graph"]["nodes"]}


STOCK = UploadedSample("s1", "ton_kho.xlsx", ("Mã hàng", "Số lượng tồn", "Trạng thái hàng"))
LEDGER = UploadedSample("s2", "so_cai.xlsx", ("Mã hàng", "Tồn sổ sách", "Ghi chú kế toán"))


def _streams(**cols: tuple[str, ...]) -> list[Stream]:
    return [Stream(name, aliases=[name], columns={norm(c) for c in header}, complete=True,
                   header=list(header)) for name, header in cols.items()]


# ── Context: the columns decide ─────────────────────────────────────────────


def test_a_rule_naming_one_streams_columns_runs_before_the_reconcile():
    """tc01/tc02 shape: the model sketched the rule AFTER the reconcile and named no
    source; its columns exist on one upload only ⇒ it cleans that stream first."""
    analysis = _analysis([_upload("Tồn kho thực tế"), _upload("Sổ cái kho")], [
        {"kind": "reconcile", "description": "đối chiếu theo mã hàng"},
        {"kind": "transform", "description": "bỏ hàng có Trạng thái hàng ngừng bán",
         "params_sketch": {"rules": [{"type": "filter", "keep": True, "column": "Trạng thái hàng",
                                      "operator": "ne", "values": ["ngừng bán"]}]}}])
    data = _compose(analysis, samples=[STOCK, LEDGER])
    types = _type_of(data)
    into_reconcile = _feeds(data, "reconcile")
    assert any(types[n] == "transform" for n in into_reconcile), into_reconcile
    assert not data["rule_questions"]
    # nothing runs after the reconcile but the report
    rec = next(i for i, t in types.items() if t == "reconcile")
    after = {e["target"] for e in data["current_graph"]["edges"] if e["source"] == rec}
    assert {types[n] for n in after} == {"report"}


def test_columns_spread_over_streams_run_after_the_fan_in():
    streams = _streams(A=STOCK.columns, B=LEDGER.columns)
    placed = place_ops({"detailed_operations": [
        {"kind": "transform", "description": "so Số lượng tồn với Tồn sổ sách",
         "params_sketch": {"rules": [{"columns": ["Số lượng tồn", "Tồn sổ sách"]}]}},
        {"kind": "reconcile"}]}, streams)
    assert not placed.on_stream and not placed.questions
    assert [op["kind"] for op in placed.main_ops] == ["transform", "reconcile"]


def test_a_tie_is_broken_by_the_hint_else_asked():
    streams = _streams(A=STOCK.columns, B=LEDGER.columns)
    shared = {"kind": "transform", "params_sketch": {"rules": [{"column": "Mã hàng"}]}}
    hinted = place_ops({"detailed_operations": [{**shared, "applies_to": "B"},
                                                {"kind": "reconcile"}]}, streams)
    assert list(hinted.on_stream) == ["B"]
    asked = place_ops({"detailed_operations": [shared, {"kind": "reconcile"}]}, streams)
    assert not asked.on_stream
    assert asked.questions[0]["reason"] == "ambiguous"
    assert asked.questions[0]["candidates"] == ["A", "B"]


def test_a_column_no_stream_has_is_asked():
    streams = _streams(A=STOCK.columns, B=LEDGER.columns)
    placed = place_ops({"detailed_operations": [
        {"kind": "detect", "applies_to": "A",
         "params_sketch": {"checks": [{"column": "Hạn sử dụng"}]}}]}, streams)
    assert not placed.on_stream and not placed.main_ops
    assert placed.questions[0]["reason"] == "unknown_columns"


def test_a_column_created_after_the_fan_in_keeps_the_rule_after_it():
    streams = _streams(A=STOCK.columns, B=LEDGER.columns)
    placed = place_ops({"detailed_operations": [
        {"kind": "reconcile"},
        {"kind": "transform", "params_sketch": {"rules": [
            {"columns": ["Số lượng tồn", "Tồn sổ sách"], "new_name": "Chênh lệch tồn"}]}},
        {"kind": "detect", "description": "Chênh lệch tồn khác 0"}]}, streams)
    assert not placed.on_stream and not placed.questions
    assert [op["kind"] for op in placed.main_ops] == ["reconcile", "transform", "detect"]


def test_short_column_words_in_prose_are_not_evidence():
    cols, _ = named_columns({"description": "lọc đơn quá 3 ngày theo Trạng thái hàng"},
                            {norm("Ngày"), norm("Trạng thái hàng")})
    assert cols == {norm("Trạng thái hàng")}


# ── Context: which stream a header / a hint belongs to ──────────────────────


def test_written_headers_bind_to_a_map_stream_by_its_item_words():
    """A header line the person wrote for one item's download ("…_chi_nhanh_a") belongs
    to the map over branches; the rule naming its columns runs on the map stream."""
    branches = _dev("Cổng hóa đơn điện tử", iterate={
        "key": "chi_nhanh", "label": "Chi nhánh",
        "values": [{"label": "Chi nhánh A", "value": "A"}, {"label": "Chi nhánh B", "value": "B"}]})
    analysis = _analysis([branches, _dev("Báo cáo BI chi tiết bán hàng")], [
        {"kind": "reconcile", "description": "đối chiếu"},
        {"kind": "transform", "description": "bỏ hoá đơn có Trạng thái hoá đơn đã huỷ",
         "params_sketch": {"rules": [{"type": "filter", "keep": True, "column": "Trạng thái hoá đơn",
                                      "operator": "not_contains", "values": ["huỷ"]}]}}],
        grounding={**GROUNDED, "headers": [
            {"file": "hoadon_chi_nhanh_a.xlsx",
             "columns": ["Số hoá đơn", "Tổng tiền", "Trạng thái hoá đơn"]},
            {"file": "bi_chi_tiet_ban_hang.csv", "columns": ["Số hoá đơn", "Doanh thu"]}]})
    data = _compose(analysis)
    types = _type_of(data)
    merge = next(i for i, t in types.items() if t == "transform" and i.endswith("_merge"))
    prep = {e["target"] for e in data["current_graph"]["edges"] if e["source"] == merge}
    assert prep and all(types[p] == "transform" for p in prep)
    assert prep <= _feeds(data, "reconcile")
    assert not data["rule_questions"]


def test_a_device_sample_binds_by_file_name():
    streams = [Stream("Xuất tồn kho phần mềm kho", aliases=["Xuất tồn kho phần mềm kho"]),
               Stream("Sổ cái ERP", aliases=["Sổ cái ERP"])]
    bind_headers(streams, [UploadedSample("x", "xuat_ton_kho.csv", ("Mã hàng", "SL"))], {})
    assert streams[0].complete and norm("SL") in streams[0].columns
    assert not streams[1].complete


def test_a_rule_named_after_a_folded_item_stays_on_the_map_once():
    """tc02 shape: three per-item sources fold into one map; the model wrote the same
    rule once per item, then the map's own concat, then the reconcile."""
    grp = {"recording_group": "kho_export"}
    items = [_dev(f"Kho {r}", iterate={"key": "kho", "values": [{"value": r}]}, **grp)
             for r in ("Bắc", "Trung", "Nam")]
    rule = {"kind": "transform", "params_sketch": {"rules": [{"type": "dedupe"}]}}
    analysis = _analysis([*items, _dev("Sổ kho ERP")], [
        *({**rule, "applies_to": f"Kho {r}", "description": f"chuẩn hoá {r}"}
          for r in ("Bắc", "Trung", "Nam")),
        {"kind": "merge", "params_sketch": {"expected_parts": [f"Kho {r}" for r in
                                                               ("Bắc", "Trung", "Nam")]}},
        {"kind": "aggregate", "description": "cộng Số lượng tồn theo Mã hàng",
         "params_sketch": {"group_by": ["Mã hàng"], "column": "Số lượng tồn"}},
        {"kind": "reconcile", "description": "đối chiếu"}], grounding=GROUNDED)
    # No header known: the aggregate after the map's own concat names no stream ⇒ asked
    # (the concat is not a fan-in, so it is not silently run on the joined data).
    asked = _compose(analysis)
    assert [q["op_index"] for q in asked["rule_questions"]] == [4]
    # The header the person wrote for one item's download places it on the map stream.
    analysis["grounding"] = {**GROUNDED, "headers": [
        {"file": "kho_bac.xlsx", "columns": ["Mã hàng", "Số lượng tồn"]},
        {"file": "so_kho_erp.csv", "columns": ["Mã hàng", "Tồn sổ sách"]}]}
    data = _compose(analysis)
    # placed now, but an aggregate whose function nobody wrote has no executable params ⇒
    # asked, never a "sum amount by id" scaffold (review PA P1)
    assert [(q["op_index"], q["reason"]) for q in data["rule_questions"]] == [
        (4, "rule_not_executable")]
    types = _type_of(data)
    assert list(types.values()).count("map") == 1
    preps = [i for i, t in types.items() if t == "transform" and "_prep_" in i]
    assert len(preps) == 1
    spec = next(s for s in data["skill_specs"] if s["skill_id"] == preps[0])
    assert [op["kind"] for op in spec["operations"]] == ["transform"]  # once
    assert set(preps) <= _feeds(data, "reconcile")
    assert sum(1 for i in types if i.endswith("_merge")) == 1  # only the map's collector


def test_resolve_needs_a_margin():
    a, b = Stream("A", aliases=["Báo cáo kho miền Bắc"]), Stream("B", aliases=["Báo cáo kho miền Nam"])
    assert resolve("bao_cao_kho.xlsx", [a, b]) is None       # same words on both
    assert resolve("kho_mien_bac.xlsx", [a, b]) == "A"


# ── Orchestration: per-item sources are ONE map ─────────────────────────────


def _tenants(n: int = 3) -> list[dict]:
    return [_dev(f"users_tenant_{i}", params=[{"key": "tenant_id", "label": "Tenant",
                                                "type": "text"}]) for i in range(1, n + 1)]


def test_item_numbered_sources_fold_into_one_map_with_their_tokens():
    """review-patch PA (CMP-3): reversed — an item-numbered NAME is no evidence of one
    recording (no address, no group, no binding): the sources stay N steps; binding them
    to one recording later raises the ``map_fold`` proposal card."""
    folded = fold_iterate_groups(_tenants(), plain=True)
    assert len(folded) == 3 and not any(ds.get("iterate") for ds in folded)
    data = _compose(_analysis(_tenants(), [{"kind": "transform", "description": "lọc"}],
                              grounding=GROUNDED))
    types = list(_type_of(data).values())
    assert types.count("map") == 0 and types.count("fetch") == 3


def test_an_ungrounded_legacy_group_keeps_its_n_steps():
    assert len(fold_iterate_groups(_tenants(), plain=False)) == 3


def test_different_reports_are_not_folded():
    reports = [_dev("Báo cáo Nhập kho"), _dev("Báo cáo Xuất kho")]
    assert len(fold_iterate_groups(reports, plain=True)) == 2


def test_one_recording_without_item_values_is_a_map_that_asks_for_its_items():
    same = [_dev("Sao kê ngân hàng", recording_group="ib"),
            _dev("Sao kê tài khoản khác", recording_group="ib")]
    data = _compose(_analysis([*same, _upload("Sổ phụ")],
                              [{"kind": "reconcile", "description": "đối chiếu"}],
                              grounding=GROUNDED))
    types = list(_type_of(data).values())
    assert types.count("map") == 1
    card = next(c for c in data["skills"] if c["config_draft"].get("param_set_proposal"))
    assert card["config_draft"]["param_set_proposal"]["rows"] == []
    asks = [q for q in data["rule_questions"] if q["kind"] == "map_items"]
    assert len(asks) == 1 and asks[0]["map_step_id"] == card["config_draft"]["map_step_id"]


# ── Validation: a rule the analyzer could not find in the words is asked ────


def test_an_ungrounded_rule_is_asked_not_composed():
    analysis = _analysis([_upload("Danh sách")], [
        {"kind": "transform", "description": "bỏ dòng trùng", "grounded": False}],
        grounding=GROUNDED)
    data = _compose(analysis)
    assert "transform" not in _type_of(data).values()
    assert [q["reason"] for q in data["rule_questions"]] == ["ungrounded"]


def test_the_real_header_regates_the_analyzers_rule_verdict():
    """Compose time: the uploaded header is definitive — a rule the analyzer kept for a
    column the file does not have is asked; the same rule on a file that has it is built."""
    op = {"kind": "transform", "quote": "bỏ hàng ngừng bán", "description": "bỏ hàng ngừng bán",
          "grounded": True, "rule": {"type": "filter", "keep": True, "columns": ["Trạng thái hàng"],
                                     "operator": "ne", "values": ["ngừng bán"]}}
    analysis = _analysis([_upload("Tồn kho thực tế")], [op],
                         grounding={**GROUNDED, "ops": {}})
    missing = UploadedSample("s1", "ton_kho.xlsx", ("Mã hàng", "Số lượng tồn"))
    asked = _compose(analysis, samples=[missing])
    assert "transform" not in _type_of(asked).values()
    assert len(asked["rule_questions"]) == 1
    built = _compose(analysis, samples=[STOCK])
    assert "transform" in _type_of(built).values() and not built["rule_questions"]


def test_a_merge_beside_a_reconcile_is_not_the_fan_in():
    """r2 tc05 shape: the model's concat of the (now folded) items has no parts; with a
    reconcile in the sketch it is not where the streams combine, so the rule after it is
    not silently run after the reconcile."""
    placed = place_ops({"detailed_operations": [
        {"kind": "merge"}, {"kind": "transform", "description": "lọc"},
        {"kind": "reconcile"}]}, [Stream("A", aliases=["A"]), Stream("B", aliases=["B"])])
    assert [q["reason"] for q in placed.questions] == ["no_evidence"]
    without = place_ops({"detailed_operations": [
        {"kind": "merge"}, {"kind": "transform", "description": "lọc"}]},
        [Stream("A", aliases=["A"]), Stream("B", aliases=["B"])])
    assert not without.questions and [o["kind"] for o in without.main_ops] == ["merge", "transform"]


def test_a_maps_own_concat_is_not_the_fan_in():
    """Without a reconcile, the map's collector (its parts all name the map) is dropped
    and does not count as where the streams combine; the join after it does."""
    m = Stream("Kho", aliases=["Kho"], members=["Kho Bắc", "Kho Nam"])
    m.aliases += m.members
    placed = place_ops({"detailed_operations": [
        {"kind": "merge", "params_sketch": {"expected_parts": ["Kho Bắc", "Kho Nam"]}},
        {"kind": "transform", "description": "cộng"},
        {"kind": "merge", "description": "ghép với bảng giá"},
        {"kind": "transform", "description": "tính tiền"}]}, [m, Stream("Giá", aliases=["Giá"])])
    assert [q["op_index"] for q in placed.questions] == [1]
    assert [o.get("description") for o in placed.main_ops] == ["ghép với bảng giá", "tính tiền"]
