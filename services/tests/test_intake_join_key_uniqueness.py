"""Khóa nối bị TRÙNG — silent-wrong nặng nhất tìm được trong quy trình đối soát sổ phụ.

Đối soát viết bằng ``join(outer) → derive(hiệu) → filter(≠0)`` chỉ đúng khi khóa nối DUY
NHẤT ở cả hai bên. Bravo tách một bút toán ngân hàng thành nhiều dòng hạch toán (21 khóa),
nên outer join nhân chúng thành tích Descartes: bút toán ``FT26239942700917`` là 4.641.000
trên sao kê và 1.000.000 + 3.641.000 trong Bravo — KHỚP hoàn toàn — vẫn bị báo thành hai
dòng lệch 3.641.000 và 1.000.000. Trên cả file: thổi phồng 77.036.800 và ~42 dòng lệch giả,
và tổng chênh lệch (+73.476.534) KHÔNG còn khớp chênh lệch tổng hai hệ thống (−3.560.266).
Sau khi gộp theo khóa trước khi nối: 69 dòng, tổng đúng bằng −3.560.266.

Không có lỗi nào ném ra ở bất kỳ đâu — nên hai lớp bảo vệ ở đây là: PHÁT HIỆN (chặn cổng
publish, nêu đúng cách sửa) và SỬA (chèn bước gộp, đánh số lại mọi tham chiếu vị trí).
"""
from __future__ import annotations

import copy

import pandas as pd

from services.api._intake_join_group_proposal import (
    propose_pre_join_group, propose_pre_join_groups,
)
from services.api._intake_join_uniqueness import (
    non_unique_join_key_issues, non_unique_join_keys,
)


def _definition_with_join(group_by: list[str] | None = None) -> dict:
    """Definition tối thiểu có một ``merge{mode:'join'}``; tùy chọn thêm op ``aggregate``."""
    ops = [{"kind": "merge", "params": {
        "mode": "join", "join_how": "outer",
        "left_on": ["BÚT TOÁN"], "right_on": ["BankTransactionId"]}}]
    steps = [{"id": "join_step", "config": {"skill_spec": {"operations": ops}}}]
    if group_by is not None:
        steps.insert(0, {"id": "group_step", "config": {"skill_spec": {"operations": [
            {"kind": "transform", "params": {"group_by": group_by, "aggregations": {}}}]}}})
    return {"steps": steps}


def _frames(bravo_dupes: bool = True) -> dict:
    bank = pd.DataFrame({"BÚT TOÁN": ["FT1", "FT2"], "PHÁT SINH CÓ": [4641000.0, 100.0]})
    ids = ["FT1", "FT1", "FT2"] if bravo_dupes else ["FT1", "FT2"]
    amounts = [1000000, 3641000, 100] if bravo_dupes else [4641000, 100]
    bravo = pd.DataFrame({"BankTransactionId": ids, "DebitAmount": amounts,
                          "DocDate": ["2026-08-27"] * len(ids)})
    return {"sao_ke": bank, "bravo": bravo}


# ── phát hiện ────────────────────────────────────────────────────────────────

def test_detects_a_repeated_join_key_and_quantifies_the_inflation():
    findings = non_unique_join_keys(_definition_with_join(), _frames())
    assert len(findings) == 1
    f = findings[0]
    assert f["sample"] == "bravo" and f["key"] == "BankTransactionId"
    assert f["repeated_keys"] == 1
    # Một khóa xuất hiện 2 lần ⇒ bước nối sinh THÊM 1 dòng sai.
    assert f["extra_rows"] == 1
    assert f["examples"] == ["FT1"]
    # Kiểu dữ liệu THẬT, để bước sửa biết cột nào là tiền cần CỘNG (không đoán theo tên).
    assert "DebitAmount" in f["numeric_columns"]
    assert "DocDate" not in f["numeric_columns"]


def test_no_finding_when_every_key_is_unique():
    assert non_unique_join_keys(_definition_with_join(), _frames(bravo_dupes=False)) == []
    assert non_unique_join_keys(_definition_with_join(), None) == []


def test_a_key_already_grouped_upstream_is_not_reported():
    """Nếu không bỏ qua, chính bước sửa do module này đề xuất sẽ lại bị nó chặn."""
    definition = _definition_with_join(group_by=["BankTransactionId"])
    assert non_unique_join_keys(definition, _frames()) == []


def test_issue_text_names_the_key_the_inflation_and_the_fix():
    issues = non_unique_join_key_issues(non_unique_join_keys(_definition_with_join(), _frames()))
    assert len(issues) == 1
    text = issues[0]
    assert "BankTransactionId" in text and "bravo" in text
    assert "Gộp" in text and "TRƯỚC" in text  # nêu đúng cách sửa, không chỉ báo lỗi


# ── sửa: chèn bước gộp + đánh số lại tham chiếu ──────────────────────────────

def _chain() -> tuple[dict, dict]:
    """Chain giống thật: 2 nhánh normalize (có bước chain NGẦM), join, derive, filter."""
    intake = {
        "transforms": [
            {"op": "normalize", "params": {"field": "PHÁT SINH CÓ"}, "from_ref": "Sao kê"},
            {"op": "normalize", "params": {"field": "NGÀY HẠCH TOÁN"}},          # ngầm ← T1
            {"op": "normalize", "params": {"field": "DebitAmount"}, "from_ref": "Bravo"},
            {"op": "normalize", "params": {"field": "DocDate"}},                  # ngầm ← T3
            {"op": "join", "params": {"how": "outer", "left_on": ["BÚT TOÁN"],
                                      "right_on": ["BankTransactionId"]},
             "left_ref": "T2", "right_ref": "T4"},
            {"op": "derive", "params": {
                "as": "Ngày chứng từ", "field": "Ngày chứng từ",
                "expr": "col['NGÀY HẠCH TOÁN'] if not_null(col['NGÀY HẠCH TOÁN'])"
                        " else col['DocDate']"}},
            {"op": "derive", "params": {"as": "Chênh lệch", "field": "Chênh lệch",
                                        "expr": "col['PHÁT SINH CÓ'] - col['DebitAmount']"}},
            {"op": "filter", "params": {"mode": "keep", "match": "any", "conditions": [
                {"op": "!=", "value": "0", "column": "Chênh lệch"}]}},
        ],
        "output": [{"name": "Kết quả", "format": "xlsx", "from_ref": "T8"}],
    }
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive": "upload", "primitive_kind": "source"},
        *[{"element_ref": f"transforms[{i}]", "primitive": "transform",
           "primitive_kind": "transform"} for i in range(4)],
        {"element_ref": "transforms[4]", "primitive": "merge", "primitive_kind": "transform"},
        {"element_ref": "transforms[5]", "primitive": "derive_column",
         "primitive_kind": "transform"},
        {"element_ref": "transforms[6]", "primitive": "derive_column",
         "primitive_kind": "transform"},
        {"element_ref": "transforms[7]", "primitive": "transform", "primitive_kind": "transform"},
        {"element_ref": "transforms[*]", "primitive": "transform", "primitive_kind": "skill_type"},
    ]}
    return intake, mapped


def test_proposal_inserts_the_group_and_renumbers_every_positional_ref():
    """KILL: tham chiếu intake theo VỊ TRÍ (``T{i+1}`` và ``transforms[i]``), nên chèn giữa
    chain phải đánh số lại tất cả — sai một chỗ là mis-wire âm thầm."""
    intake, mapped = _chain()
    finding = {"key": "BankTransactionId", "columns": ["BankTransactionId", "DebitAmount",
                                                      "DocDate"],
               "numeric_columns": ["DebitAmount"]}

    assert propose_pre_join_group(intake, finding, mapped) is True

    transforms = intake["transforms"]
    assert len(transforms) == 9
    group = transforms[4]
    assert group["op"] == "group" and group["auto_proposed"] is True
    assert group["from_ref"] == "T4"            # nguồn cũ của nhánh Bravo
    assert group["params"]["by"] == ["BankTransactionId"]
    # Tiền được CỘNG; cột không phải số thì lấy giá trị đầu.
    assert group["params"]["agg"]["DebitAmount"] == "sum"
    assert group["params"]["agg"].get("DocDate") == "first"
    # Và bước gộp KHÔNG được đổi tên cột: shape ``agg`` map sinh ``as`` = f"{func}_{field}"
    # (→ 'sum_DebitAmount'), nên phải kèm shape ``aggregations`` với ``as`` = tên GỐC. Report
    # chọn + gắn nhãn cột theo tên, nên đổi tên là làm bẩn ngay file kết quả.
    by_field = {a["field"]: a for a in group["params"]["aggregations"]}
    assert by_field["DebitAmount"] == {"field": "DebitAmount", "func": "sum",
                                       "as": "DebitAmount"}
    assert by_field["DocDate"] == {"field": "DocDate", "func": "first", "as": "DocDate"}
    # Không gộp cột của nguồn KIA, cũng không gộp cột do chain sinh ra.
    assert "PHÁT SINH CÓ" not in group["params"]["agg"]
    assert "Chênh lệch" not in group["params"]["agg"]

    # join dịch xuống T6, nhánh phải trỏ vào bước gộp (T5), nhánh trái giữ nguyên.
    join = transforms[5]
    assert join["op"] == "join"
    assert join["right_ref"] == "T5" and join["left_ref"] == "T2"
    # output dịch T8 → T9.
    assert intake["output"][0]["from_ref"] == "T9"
    # mapped: mọi chỉ số >= 4 dịch lên 1, và bước gộp được đăng ký là 'aggregate'
    # (thiếu entry này thì builder bỏ qua bước sửa — im lặng).
    refs = {m["element_ref"]: m["primitive"] for m in mapped["mapped"]}
    assert refs["transforms[4]"] == "aggregate"
    assert refs["transforms[5]"] == "merge"
    assert refs["transforms[6]"] == "derive_column"
    assert refs["transforms[7]"] == "derive_column"
    assert refs["transforms[8]"] == "transform"
    assert refs["transforms[*]"] == "transform"


def test_proposal_pins_an_implicit_chain_it_displaces():
    """Bước KHÔNG có ref thì chain NGẦM từ bước liền trước. Nếu chèn vào đúng vị trí nó
    mà không gắn ref tường minh, nó sẽ âm thầm tiêu thụ bước vừa chèn."""
    intake, mapped = _chain()
    # Bỏ ref tường minh của join → nó chain ngầm từ T4.
    join = intake["transforms"][4]
    del join["left_ref"]
    del join["right_ref"]
    propose_pre_join_group(intake, {"key": "BankTransactionId",
                                    "columns": ["BankTransactionId", "DebitAmount"],
                                    "numeric_columns": ["DebitAmount"]}, mapped)
    # Không xác định được nhánh nào ⇒ KHÔNG chèn bừa (join không có ref để gộp).
    assert all(not t.get("auto_proposed") for t in intake["transforms"])


def test_proposal_is_idempotent():
    """Chạy dry-run lần hai không được xếp thêm một bước gộp nữa."""
    intake, mapped = _chain()
    finding = {"key": "BankTransactionId", "columns": ["BankTransactionId", "DebitAmount"],
               "numeric_columns": ["DebitAmount"]}
    assert propose_pre_join_group(intake, finding, copy.deepcopy(mapped)) is True
    n = len(intake["transforms"])
    assert propose_pre_join_group(intake, finding, mapped) is False
    assert len(intake["transforms"]) == n
    assert propose_pre_join_groups(intake, [finding], mapped) == 0


def test_proposal_noop_when_no_join_uses_the_key():
    intake, mapped = _chain()
    assert propose_pre_join_group(
        intake, {"key": "CộtKhôngLiênQuan", "columns": [], "numeric_columns": []}, mapped
    ) is False
    assert len(intake["transforms"]) == 8


# ── nối vào route: dry-run refuse + đề xuất được PERSIST ─────────────────────

def test_dry_run_persist_proposes_the_group_without_mutating_the_caller_spec():
    """Mắt nối cuối: một dry-run báo khóa trùng phải (a) KHÔNG thoả cổng publish,
    (b) persist bước gộp đề xuất vào intake, (c) xoá definition đã dựng (chain đổi rồi),
    (d) KHÔNG mutate spec của caller — route ghi bằng giá trị trả về."""
    from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY, dry_run_persist_updates

    intake = {
        "transforms": [
            {"op": "normalize", "params": {"field": "DebitAmount"}, "from_ref": "Bravo"},
            {"op": "join", "params": {"how": "outer", "left_on": ["BÚT TOÁN"],
                                      "right_on": ["BankTransactionId"]},
             "left_ref": "Sao kê", "right_ref": "T1"},
            {"op": "derive", "params": {"as": "Chênh lệch", "field": "Chênh lệch",
                                        "expr": "col['PHÁT SINH CÓ'] - col['DebitAmount']"}},
        ],
        "output": [{"name": "KQ", "format": "xlsx", "from_ref": "T3"}],
    }
    mapped = {"mapped": [{"element_ref": f"transforms[{i}]", "primitive": "x",
                          "primitive_kind": "transform"} for i in range(3)]}
    spec = {"intake": intake, "mapped": mapped, "definition": {"steps": ["stale"]}}
    data = {"ok": False, "issues": ["..."], "join_key_duplicates": [{
        "sample": "bravo", "key": "BankTransactionId", "repeated_keys": 21,
        "extra_rows": 21, "examples": ["FT1"], "numeric_columns": ["DebitAmount"],
        "columns": ["BankTransactionId", "DebitAmount"]}]}

    updates, gate_ok = dry_run_persist_updates(spec, "frt", "X", data, {})

    assert gate_ok is False  # một dry-run đã refuse KHÔNG bao giờ mở cổng publish
    assert data["join_group_proposed"] == 1
    persisted = updates[_INTAKE_SPEC_KEY]
    assert persisted["definition"] is None  # chain đổi ⇒ definition cũ phải bị bỏ
    transforms = persisted["intake"]["transforms"]
    assert [t["op"] for t in transforms] == ["normalize", "group", "join", "derive"]
    assert transforms[1]["auto_proposed"] is True
    assert transforms[1]["from_ref"] == "T1"
    assert transforms[2]["right_ref"] == "T2"          # join ăn đầu ra đã gộp
    assert persisted["intake"]["output"][0]["from_ref"] == "T4"
    refs = {m["element_ref"]: m["primitive"] for m in persisted["mapped"]["mapped"]}
    assert refs["transforms[1]"] == "aggregate"
    # Spec của caller KHÔNG bị sửa tại chỗ.
    assert all(not t.get("auto_proposed") for t in intake["transforms"])
    assert spec["definition"] == {"steps": ["stale"]}


def test_dry_run_persist_is_untouched_when_no_duplicate_key():
    from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY, dry_run_persist_updates

    spec = {"intake": {"transforms": []}, "definition": {"steps": ["keep"]}}
    data = {"ok": True}
    updates, gate_ok = dry_run_persist_updates(spec, "frt", "X", data, {})
    # Không có finding ⇒ không đề xuất gì, và definition đã dựng KHÔNG bị bỏ.
    assert "join_group_proposed" not in data
    assert _INTAKE_SPEC_KEY not in updates or updates[_INTAKE_SPEC_KEY].get("definition")
    assert spec["definition"] == {"steps": ["keep"]}


def test_dry_run_for_session_refuses_on_a_repeated_join_key():
    """Guard CHÍNH phải đỏ khi bị bỏ: ``dry_run_for_session`` phải REFUSE (ok=False)
    trước khi chạy chain, nêu issue, và KHÔNG thoả cổng publish.

    Đây là nhánh người dùng thật đi qua (route gọi hàm này), nên nó cần test riêng —
    test ở tầng ``non_unique_join_keys`` không phủ được việc refuse có chặn thật hay không.
    """
    from services.api._intake_definition import gate_trial_status_from_dry_run
    from services.api._intake_dry_run import dry_run_for_session

    # Dùng lại fixture 2-nguồn của file test cạnh bên (cùng đội đối soát) thay vì nhân bản.
    from services.tests.test_intake_vietnamese_source_grounding import (
        _BANK_SOURCE, _csv, _two_source_definition, _two_source_intake, _two_source_mapped,
    )

    # Bravo tách 1 bút toán thành 2 dòng hạch toán → khóa nối TRÙNG.
    bank = _csv(["BÚT TOÁN", "PHÁT SINH CÓ"], [["FT1", "4641000"], ["FT2", "100"]])
    bravo = _csv(["BankTransactionId", "DebitAmount"],
                 [["FT1", "1000000"], ["FT1", "3641000"], ["FT2", "100"]])
    spec = {"intake": _two_source_intake(), "mapped": _two_source_mapped(),
            "definition": _two_source_definition()}
    # Tên file khớp tên nguồn để bind được — nếu không, dry-run refuse vì lý do KHÁC và
    # test sẽ xanh/đỏ vì sai nguyên nhân.
    files = [(f"{_BANK_SOURCE}.csv", bank), ("BravoMB 27.8.csv", bravo)]

    result = dry_run_for_session(spec, "frt", "Đối soát", files)

    assert result.get("ok") is False, "khóa trùng phải bị REFUSE trước khi chạy chain"
    assert result.get("join_key_duplicates"), "phải trả finding để route đề xuất bước gộp"
    assert any("BankTransactionId" in i for i in result.get("issues") or [])
    # Chain KHÔNG được chạy → không có preview per-op để nhìn như một kết quả hợp lệ.
    assert "preview" not in result
    # Và một dry-run đã refuse KHÔNG bao giờ mở cổng publish.
    assert gate_trial_status_from_dry_run(spec, "frt", "Đối soát", result) is None
