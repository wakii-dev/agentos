"""Golden round 5 · R5 — placement evidence, key rules folded into the reconcile, column-less
rules asked back (spec ``teach-recorded-workflow-e2e`` R-2 / R-9, D-2). Synthetic, generic
analyses (warehouse / HR / sales words); pure tests — no network, no model.

Red when removed (each verified by reverting the named piece in place):
* ``named_columns`` structured-first: a rule whose structured columns are one stream's but
  whose words also spell another stream's column is moved after the fan-in (P1);
* … structured operands: a derive ``A + B - C`` over three streams is pinned on one stream
  before the merge (P2);
* ``place_ops`` unknown-header hint: a rule hinted at a stream whose header is unknown is
  placed on the stream that owns the column (P3b);
* ``_key_rule_of`` / ``_with_key_rules``: a normalise rule on the reconcile key becomes a
  preparation step on a stream (P3a);
* ``RULE_REQUIREMENTS`` normalize / aggregate → ``columns``: a column-less normalise is
  composed as a step that does nothing asked (V).
"""
from __future__ import annotations

from services.runtime.ai._column_ownership import Stream, named_columns, norm, place_ops
from services.runtime.ai._op_grounding import ground_operations
from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.team_compose import compose_team_from_analysis

OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _dev(name: str) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy"}


def _upload(name: str) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "upload",
            "description": f"File {name}"}


def _analysis(sources: list[dict], ops: list[dict]) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kiểm tra",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops}


def _compose(analysis: dict, samples=None) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử", samples=samples)
    assert result["ok"], result
    return result["data"]


def _stream(name: str, header: tuple[str, ...] | None) -> Stream:
    if header is None:                                   # header unknown (nothing bound)
        return Stream(name, aliases=[name])
    return Stream(name, aliases=[name], columns={norm(c) for c in header}, complete=True,
                  header=list(header))


ORDERS = ("Mã đơn", "Kênh bán", "Số lượng", "Thành tiền")
PAYMENTS = ("Số chứng từ", "Mã đơn", "Số tiền", "Ngày nhận")


# ── P1: structured columns win over words ───────────────────────────────────

def test_structured_columns_decide_even_when_the_words_name_another_streams_column():
    streams = [_stream("Đơn hàng", ORDERS), _stream("Thu tiền", PAYMENTS)]
    rule = {"kind": "transform", "applies_to": "Đơn hàng",
            # the words also spell the payment stream's "Số chứng từ" and "Số tiền"
            "description": "giữ đơn bán lẻ, cộng Thành tiền theo Số chứng từ như bên Số tiền",
            "params_sketch": {"rules": [
                {"type": "filter", "columns": ["Kênh bán"], "operator": "eq",
                 "values": ["bán lẻ"]},
                {"type": "aggregate", "columns": ["Thành tiền"]}]}}
    placed = place_ops({"detailed_operations": [rule, {"kind": "reconcile"}]}, streams)
    assert list(placed.on_stream) == ["Đơn hàng"]
    assert [op["kind"] for op in placed.main_ops] == ["reconcile"]


def test_words_are_still_read_when_the_structure_names_no_column():
    vocab = {norm(c) for c in ORDERS + PAYMENTS}
    read, _ = named_columns({"kind": "transform", "description": "bỏ dòng thiếu Ngày nhận"},
                            vocab)
    assert read == {norm("Ngày nhận")}


# ── P2: structured operands are read exactly ────────────────────────────────

def test_a_derive_expression_reads_every_operand_that_is_a_column():
    vocab = {norm(c) for c in ("Tồn đầu", "Nhập", "Xuất", "Mã hàng")}
    op = {"kind": "transform", "description": "tính Tồn cuối = Tồn đầu + Nhập - Xuất",
          "params_sketch": {"rules": [{"type": "derive", "values": ["Tồn đầu + Nhập - Xuất"]}]}}
    read, _ = named_columns(op, vocab)
    assert read == {norm("Tồn đầu"), norm("Nhập"), norm("Xuất")}


def test_a_derive_over_three_streams_runs_after_the_merge():
    streams = [_stream("Đầu kỳ", ("Mã hàng", "Tồn đầu")), _stream("Nhập", ("Mã hàng", "Nhập")),
               _stream("Xuất", ("Mã hàng", "Xuất"))]
    derive = {"kind": "transform", "description": "tính Tồn cuối = Tồn đầu + Nhập - Xuất",
              "params_sketch": {"rules": [{"type": "derive",
                                           "values": ["Tồn đầu + Nhập - Xuất"]}]}}
    placed = place_ops({"detailed_operations": [
        {"kind": "merge", "params_sketch": {"expected_parts": ["Đầu kỳ", "Nhập", "Xuất"]}},
        derive]}, streams)
    assert not placed.on_stream and not placed.questions
    assert [op["kind"] for op in placed.main_ops] == ["merge", "transform"]


# ── P3b: an unknown header is no evidence of absence ────────────────────────

def test_a_hint_at_a_stream_with_unknown_header_wins_over_the_known_owner():
    streams = [_stream("Cổng đối tác", None), _stream("Danh sách nội bộ", ("Mã NV", "Họ tên"))]
    rule = {"kind": "transform", "description": "bỏ dòng thiếu Mã NV",
            "rule": {"type": "drop_empty", "columns": ["Mã NV"]}}
    hinted = place_ops({"detailed_operations": [{**rule, "applies_to": "Cổng đối tác"},
                                                {"kind": "reconcile"}]}, streams)
    assert list(hinted.on_stream) == ["Cổng đối tác"]
    # no hint: the stream that is known to hold the column keeps the rule (unchanged)
    plain = place_ops({"detailed_operations": [rule, {"kind": "reconcile"}]}, streams)
    assert list(plain.on_stream) == ["Danh sách nội bộ"]


# ── P3a: a key normalisation belongs to the reconcile ───────────────────────

def _key_rule(stream: str) -> dict:
    return {"kind": "transform", "applies_to": stream, "quote": "bỏ khoảng trắng khi so",
            "description": "Làm sạch Mã NV trước khi so.",
            # review-patch PA (CMP-2): a key rule folds only when its values are the
            # executor's own normalizers — "bỏ khoảng trắng" = ``trim``.
            "rule": {"type": "normalize", "columns": ["Mã NV"], "operator": "normalize",
                     "values": ["trim"]}}


def _key_case() -> dict:
    return _analysis([_dev("Cổng đối tác"), _upload("Danh sách nội bộ")], [
        _key_rule("Cổng đối tác"), _key_rule("Danh sách nội bộ"),
        {"kind": "reconcile", "description": "Khớp hai danh sách theo Mã NV.",
         "params_sketch": {"key": "Mã NV", "left_ref": "Cổng đối tác",
                           "right_ref": "Danh sách nội bộ"}},
        {"kind": "report", "description": "Xuất file kết quả."}])


INTERNAL = UploadedSample("s1", "danh_sach_noi_bo.xlsx", ("Mã NV", "Họ tên", "Phòng ban"))


def test_a_normalise_rule_on_the_reconcile_key_is_folded_into_the_reconcile():
    data = _compose(_key_case(), samples=[INTERNAL])
    types = [n["type"] for n in data["current_graph"]["nodes"]]
    assert "transform" not in types, types                    # no stream step, either side
    assert not data["rule_questions"]
    rec = next(s for s in data["skill_specs"] if s["skill_type"] == "reconcile")
    assert "trim" in rec["operations"][0]["params"]["key_normalize"]  # both sides, run time
    mission = rec["mission"]
    assert mission.count("Làm sạch Mã NV trước khi so.") == 1, mission   # said once


def test_key_rules_are_recorded_and_only_pure_key_normalisations_fold():
    streams = [_stream("A", ("Mã NV", "Họ tên")), _stream("B", ("Mã NV", "Lương"))]
    reconcile = {"kind": "reconcile", "description": "khớp",
                 "params_sketch": {"key": "Mã NV + Họ tên"}}
    off_key = {"kind": "transform", "applies_to": "A", "description": "chuẩn hoá Họ tên",
               "rule": {"type": "normalize", "columns": ["Lương"]}}
    mixed = {"kind": "transform", "applies_to": "A", "description": "lọc và chuẩn hoá",
             "params_sketch": {"rules": [
                 {"type": "normalize", "columns": ["Mã NV"]},
                 {"type": "filter", "columns": ["Họ tên"], "operator": "not_empty"}]}}
    key = {**_key_rule("A"), "rule": {"type": "normalize", "columns": ["Mã NV", "Họ tên"],
                                      "values": ["upper"]}}
    placed = place_ops({"detailed_operations": [off_key, mixed, key, reconcile]}, streams)
    assert placed.key_rules == {3: [(2, key)]}                 # composite key ⊇ its columns
    assert {s: [i for i, _ in ops] for s, ops in placed.on_stream.items()} == {"B": [0],
                                                                                "A": [1]}
    assert "(Chuẩn hoá khoá khi so: Làm sạch Mã NV trước khi so.)" in \
        placed.main_ops[-1]["description"]
    assert placed.main_ops[-1]["params_sketch"]["key_normalize"] == ["upper"]


def test_a_key_normalisation_with_no_reconcile_after_it_stays_a_stream_step():
    streams = [_stream("A", ("Mã NV", "Họ tên")), _stream("B", ("Mã NV", "Lương"))]
    placed = place_ops({"detailed_operations": [
        {"kind": "reconcile", "params_sketch": {"key": "Mã NV"}}, _key_rule("A")]}, streams)
    assert not placed.key_rules
    assert [i for i, _ in placed.on_stream.get("A", [])] == [1]


# ── V: a column-scoped rule naming no column is asked, never a do-nothing step ─

TEXT = ("Mỗi tháng em tải hai file kho, chuẩn hoá dữ liệu từng file, gộp hai file theo "
        "Mã hàng rồi xuất file.")


def test_a_column_less_normalise_is_held_as_a_question_and_composes_no_step():
    ops = [{"kind": "transform", "applies_to": "Kho A", "quote": "chuẩn hoá dữ liệu từng file",
            "description": "Chuẩn hoá dữ liệu file A.", "rule": {"type": "normalize"}},
           {"kind": "merge", "quote": "gộp hai file theo Mã hàng", "description": "Gộp",
            "params_sketch": {"expected_parts": ["Kho A", "Kho B"]}},
           {"kind": "report", "quote": "rồi xuất file", "description": "Xuất file"}]
    grounded, _ = ground_operations(_analysis([_upload("Kho A"), _upload("Kho B")], ops), TEXT)
    held = grounded["detailed_operations"][0]
    assert held["grounded"] is False and held["grounding_issues"] == [{"code": "column_missing"}]
    assert [q["op_index"] for q in grounded["rule_questions"]] == [0]
    data = _compose({**grounded, "grounding": {"version": 1, "period": None,
                                               **grounded["grounding"]}})
    assert "transform" not in {n["type"] for n in data["current_graph"]["nodes"]
                               if n["id"] != "op_0_merge"}
    assert any(q.get("kind") == "transform" for q in data["rule_questions"])


def test_an_aggregate_naming_its_column_inside_an_operand_object_is_grounded():
    """The model's shape ``values: [{column, aggregation}]`` names the column — not a
    column-less aggregate (red when ``_from_mapping`` ignores operand objects)."""
    text = ("Mỗi tuần em cộng số giờ tăng ca theo mã nhân viên rồi xuất file.\n"
            "- cham_cong.xlsx: Mã NV | Họ tên | Giờ tăng ca")
    op = {"kind": "transform", "quote": "cộng số giờ tăng ca theo mã nhân viên",
          "description": "Tổng giờ tăng ca theo Mã NV",
          "params_sketch": {"rules": [{"type": "aggregate", "operator": "aggregate",
                                       "values": [{"column": "Giờ tăng ca",
                                                   "aggregation": "sum"}]}]}}
    grounded, _ = ground_operations(_analysis([_upload("Chấm công")], [op]), text)
    assert grounded["detailed_operations"][0]["grounded"] is True
    unknown = {**op, "params_sketch": {"rules": [{"type": "aggregate", "values": [
        {"column": "Giờ làm đêm", "aggregation": "sum"}]}]}}
    held, _ = ground_operations(_analysis([_upload("Chấm công")], [unknown]), text)
    assert held["detailed_operations"][0]["grounding_issues"] == [
        {"code": "column_unknown", "column": "Giờ làm đêm"}]
