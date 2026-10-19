"""Hai lỗi chặn tìm được khi test quy trình "Đối soát sổ phụ ngân hàng" trên CI.

Cả hai làm một đội hợp lệ KHÔNG thể kích hoạt, và cả hai chỉ lộ ra với nguồn/cột
đặt tên TIẾNG VIỆT — nên lane test ASCII cũ xanh suốt:

  A. ``_intake_dry_run.norm_name`` giữ nguyên DẤU, còn ``input_ref`` lại do
     ``slugify`` sinh ra (đã bỏ dấu) → nguồn tên tiếng Việt không bao giờ bind
     được file mẫu, dry-run đổ domino ``unresolved input_ref``. Nguồn tên ASCII
     cạnh nó thì bind bình thường (nên lỗi trông như "chỉ 1 skill fail").

  B. ``ground_columns`` chỉ ground các site param có cấu trúc, KHÔNG ground
     ``col['…']`` trong ``derive.expr``. Extractor thật viết tên cột theo văn xuôi
     yêu cầu (``col['Phát sinh có']``) trong khi header thật là HOA
     (``'PHÁT SINH CÓ'``); ``referenced_columns`` lại ĐỌC chính các subscript đó
     → resolver và cổng cột lệch nhau, sinh blocker COLUMN_NOT_IN_SAMPLE ảo trên
     một chain mà mọi cột đều có thật → activate 422.
"""
from __future__ import annotations

import collections

from services.api._intake_column_gate import ground_columns
from services.api._intake_dry_run import _match_frame, norm_name, run_dry_run
from services.runtime.ai._intake_build_parts import slugify
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_column_check import unresolved_columns

# Header THẬT của sao kê MB (dòng 7 của file ngân hàng xuất ra) — chữ HOA.
_BANK_HEADER = ["STT", "NGÀY GIAO DỊCH", "NGÀY HẠCH TOÁN", "PHÁT SINH NỢ",
                "PHÁT SINH CÓ", "SỐ DƯ", "NỘI DUNG", "BÚT TOÁN"]
_BRAVO_HEADER = ["DocDate", "DebitAmount", "BankTransactionId"]

_BANK_SOURCE = "Bảng kết quả giao dịch"


# ── A. bind file mẫu cho nguồn tên tiếng Việt ────────────────────────────────

def test_norm_name_folds_vietnamese_diacritics_to_match_the_slug():
    """Khoá so khớp phải fold dấu, vì ``input_ref`` sinh từ ``slugify`` đã bỏ dấu."""
    assert slugify(_BANK_SOURCE, fallback="src") == "bang_ket_qua_giao_dich"
    # Khoá của tên file (còn dấu) phải trùng khoá của slug (không dấu).
    assert norm_name(_BANK_SOURCE) == "bangketquagiaodich"
    assert norm_name(_BANK_SOURCE) in norm_name("bang_ket_qua_giao_dich_upload")


def test_match_frame_binds_a_vietnamese_named_sample():
    """KILL lỗi A: file mẫu tên tiếng Việt phải vào đúng slot upload của nó."""
    frames = {_BANK_SOURCE: "FRAME_BANK", "BravoMB 27.8": "FRAME_BRAVO"}
    # Trước fix: None (chỉ nguồn ASCII bind được) → cả chain ``unresolved input_ref``.
    assert _match_frame("bang_ket_qua_giao_dich_upload", True, frames) == "FRAME_BANK"
    assert _match_frame("bravomb_27_8_upload", True, frames) == "FRAME_BRAVO"


def test_ascii_matching_is_unchanged():
    """Fold dấu là SIÊU TẬP của hành vi cũ — tên ASCII khớp y như trước."""
    assert norm_name("file_CQT-01 ") == "filecqt01"
    frames = {"cqt": "FRAME_CQT"}
    assert _match_frame("file_cqt_upload", True, frames) == "FRAME_CQT"
    # Không khớp thì vẫn là không khớp (fold dấu không được nới lỏng thành bind bừa).
    assert _match_frame("file_bi_upload", False, {"cqt": "F", "bi2": "G"}) is None


# ── B. ground cột trong biểu thức derive ─────────────────────────────────────

def test_ground_columns_grounds_col_refs_inside_a_derive_expr():
    """KILL lỗi B: tên cột văn xuôi trong ``col['…']`` phải bind về header thật,
    nếu không cổng cột sẽ báo cột ảo trên chain hoàn toàn hợp lệ."""
    header = [*_BANK_HEADER, *_BRAVO_HEADER]
    intake = {"transforms": [
        {"op": "normalize", "params": {"ops": ["strip_apostrophe"], "field": "Phát sinh có"}},
        {"op": "derive", "params": {
            "as": "Số bút toán", "field": "Số bút toán",
            "expr": "col['Bút toán'] if not_null(col['Bút toán']) else col['BankTransactionId']"}},
        {"op": "derive", "params": {
            "as": "Chênh lệch", "field": "Chênh lệch",
            "expr": "(col['Phát sinh có'] if not_null(col['Phát sinh có']) else 0)"
                    " - (col['DebitAmount'] if not_null(col['DebitAmount']) else 0)"}},
        {"op": "filter", "params": {"mode": "keep", "match": "any", "conditions": [
            {"op": "!=", "value": "0", "column": "Chênh lệch"}]}},
    ]}

    grounded, issues = ground_columns(intake, header)

    assert issues == []
    transforms = grounded["transforms"]
    # Site param có cấu trúc: vẫn ground như trước.
    assert transforms[0]["params"]["field"] == "PHÁT SINH CÓ"
    # Trong biểu thức: giờ cũng ground (trước fix còn nguyên 'Bút toán'/'Phát sinh có').
    assert "col['BÚT TOÁN']" in transforms[1]["params"]["expr"]
    assert "col['Bút toán']" not in transforms[1]["params"]["expr"]
    assert "col['PHÁT SINH CÓ']" in transforms[2]["params"]["expr"]
    # Cột do bước trước SINH RA là authoritative — không được remap (RC-2).
    assert transforms[2]["params"]["as"] == "Chênh lệch"
    assert transforms[3]["params"]["conditions"][0]["column"] == "Chênh lệch"
    # Và cổng cột không còn cột ảo nào → readiness không bị chặn oan.
    assert unresolved_columns(transforms, header) == []


def test_ground_columns_still_fails_loud_on_an_ambiguous_expr_ref():
    """Ground biểu thức KHÔNG được nới thành đoán bừa: tên khớp ≥2 header là
    refusal có tên (RC-2), không phải im lặng chọn một cột."""
    header = ["PHÁT SINH NỢ", "PHÁT SINH CÓ"]
    intake = {"transforms": [
        {"op": "derive", "params": {"as": "X", "field": "X", "expr": "col['Phát sinh']"}},
    ]}
    grounded, issues = ground_columns(intake, header)
    assert issues, "một ref nhập nhằng phải sinh issue chặn"
    # Không cột nào bị chọn bừa — ref giữ nguyên để cổng cột gọi tên nó.
    assert "col['Phát sinh']" in grounded["transforms"][0]["params"]["expr"]


# ── Real-path: cả hai lỗi cùng chặn một đội 2-nguồn tên tiếng Việt ───────────

def _two_source_intake() -> dict:
    """Intake của đội đối soát 2 nguồn upload: một nguồn tên TIẾNG VIỆT, một nguồn
    ASCII — đúng hình dạng quy trình đối soát sổ phụ ngân hàng."""
    return {
        "goal": "Đối soát sổ phụ ngân hàng",
        "sources": [
            {"name": _BANK_SOURCE, "kind": "file", "auth": "none", "role": "input",
             "description": "Sao kê MB"},
            {"name": "BravoMB 27.8", "kind": "file", "auth": "none", "role": "input",
             "description": "Bravo"},
            {"name": "Kết quả đối soát", "kind": "file", "auth": "none", "role": "output",
             "description": "out"},
        ],
        "transforms": [
            {"op": "join", "params": {"how": "outer", "left_on": ["BÚT TOÁN"],
                                      "right_on": ["BankTransactionId"]},
             "left_ref": _BANK_SOURCE, "right_ref": "BravoMB 27.8"},
            {"op": "derive", "params": {
                "as": "Chênh lệch", "field": "Chênh lệch",
                "expr": "(col['PHÁT SINH CÓ'] if not_null(col['PHÁT SINH CÓ']) else 0)"
                        " - (col['DebitAmount'] if not_null(col['DebitAmount']) else 0)"},
             "from_ref": "T1"},
        ],
        "output": [{"name": "Kết quả đối soát", "format": "xlsx", "description": "out"}],
        "schedule": {"mode": "manual"},
    }


def _two_source_mapped() -> dict:
    """MappedProposal khớp với :func:`_two_source_intake`."""
    return {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "form-upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "sources[1]", "primitive_kind": "source", "primitive": "form-upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform", "primitive": "join",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[1]", "primitive_kind": "transform",
         "primitive": "derive_column", "confidence": 0.9, "rationale": "x", "unknown": False},
    ], "unmapped": [], "readiness": {"ok": True, "issues": []}}


def _two_source_definition() -> dict:
    """WorkflowDefinition dựng từ intake + mapped ở trên, qua builder THẬT."""
    result = build_from_mapped(
        _two_source_intake(), _two_source_mapped(), tenant_id="frt", name="Đối soát sổ phụ")
    assert result["ok"], result.get("issues")
    return result["definition"]


def _csv(header: list[str], rows: list[list[str]]) -> bytes:
    lines = [",".join(header), *[",".join(r) for r in rows]]
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_dry_run_binds_both_samples_and_executes_the_chain():
    """KILL lỗi A end-to-end qua builder + dry-run THẬT: nguồn tên tiếng Việt
    nhận được file của nó, nên chain chạy thật thay vì một loạt
    ``unresolved input_ref`` (trước fix: chỉ skill ASCII pass)."""
    definition = _two_source_definition()
    files = [
        # Tên file người dùng thật sẽ đặt — có dấu, như nguồn.
        (f"{_BANK_SOURCE}.csv", _csv(["BÚT TOÁN", "NGÀY HẠCH TOÁN", "PHÁT SINH CÓ"],
                                     [["FT001", "28/08/2026", "55200"],
                                      ["FT002", "28/08/2026", "12000"]])),
        ("BravoMB 27.8.csv", _csv(["BankTransactionId", "DocDate", "DebitAmount"],
                                  [["FT001", "2026-08-27", "55200"],
                                   ["FT003", "2026-08-27", "780000"]])),
    ]

    result = run_dry_run(definition, files)

    per_op = result["preview"]["per_op"]
    statuses = collections.Counter(o.get("status") for o in per_op)
    assert statuses["error"] == 0, [o for o in per_op if o.get("status") == "error"]
    # Mọi op đều CHẠY THẬT: 2 upload + join + derive + report.
    assert statuses["ok"] == 5
    # Outer join giữ cả FT002 (chỉ ở sao kê) và FT003 (chỉ ở Bravo) → 3 dòng.
    join = next(o for o in per_op if o.get("skill_id") == "transform_0_join")
    assert join["rows"] == 3
    # Và cột chênh lệch tính được trên đúng 3 dòng đó.
    derive = next(o for o in per_op if o.get("skill_id") == "transform_1_derive")
    assert derive["rows"] == 3


def test_persisted_dry_run_binds_two_sources_with_identical_filenames(monkeypatch):
    """The persisted lane trusts source identity, even when filenames collide."""
    from services.api import _intake_dry_run_persisted as persisted
    from services.api import _source_sample_resolver as resolver

    left = _csv(["BÚT TOÁN", "PHÁT SINH CÓ"], [["FT001", "55200"]])
    right = _csv(["BankTransactionId", "DebitAmount"], [["FT001", "55200"]])
    content = {_BANK_SOURCE: left, "BravoMB 27.8": right}
    monkeypatch.setattr(resolver, "get_source_sample_bytes", lambda _t, _s, name, _f: content[name])
    definition = _two_source_definition()
    monkeypatch.setattr(persisted, "resolve_definition", lambda *_args, **_kwargs: {
        "ok": True, "definition": definition,
    })
    spec = {
        "intake": _two_source_intake(),
        "source_samples": {
            name: {"kind": "upload", "content_kind": "table", "revision": 1,
                   "files": [{"filename": "same.csv"}]}
            for name in content
        },
    }
    result = persisted.dry_run_persisted_samples(spec, "frt", "session", "Đối soát")
    assert result["ok"]
    assert result["overall_status"] == "pass"
    assert {row["source_name"] for row in result["source_samples_used"]} == set(content)
    assert not [op for op in result["preview"]["per_op"] if op["status"] == "error"]


# ── C. "chuyển về dạng số" phải có op thật, không rơi về strip_apostrophe ─────

def test_normalize_lowers_number_op_to_a_cast_rule_after_the_cleanups():
    """KILL lỗi C: từ vựng normalize phải có op SỐ, và nó lowering thành rule
    ``cast`` chạy SAU các bước làm sạch chuỗi.

    ``_normalize_series`` luôn trả về chuỗi, nên không op normalize nào đổi được
    ``'55,200'`` thành số. Trước fix, "chuyển cột về dạng số" không có token nào
    để map, extractor chọn ``strip_apostrophe``, và phép trừ đầu tiên chết với
    ``unsupported operand type(s) for -: 'int' and 'str'``."""
    from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue

    rules, issue = normalize_rules_or_issue(
        {"field": "PHÁT SINH CÓ", "ops": ["strip_apostrophe", "number"]})
    assert issue is None
    # Làm sạch TRƯỚC, parse số SAU — đảo lại thì dấu nháy Excel làm parse thất bại.
    assert rules == [
        {"type": "normalize", "field": "PHÁT SINH CÓ", "ops": ["strip_apostrophe"]},
        {"type": "cast", "field": "PHÁT SINH CÓ", "to_type": "number"},
    ]


def test_normalize_number_op_accepts_the_vietnamese_spellings():
    """Extractor/FE viết bằng tiếng Việt — các cách viết thường gặp phải map được."""
    from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue

    for spelling in ("số", "dạng số", "chuyển về dạng số", "chuyen ve dang so",
                     "number", "numeric", "to_number"):
        rules, issue = normalize_rules_or_issue({"field": "DebitAmount", "ops": [spelling]})
        assert issue is None, spelling
        # Chỉ có op số → chỉ một rule cast, KHÔNG có normalize rỗng.
        assert rules == [{"type": "cast", "field": "DebitAmount", "to_type": "number"}], spelling


def test_normalize_number_into_a_new_column_refuses_honestly():
    """``cast`` ghi tại chỗ (không có ``as``), nên "vừa đổi sang số vừa sang cột mới"
    mà không có bước làm sạch nào mang giá trị qua đó phải REFUSE, không được âm
    thầm bỏ qua ``as`` (map-or-refuse)."""
    from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue

    rules, issue = normalize_rules_or_issue(
        {"field": "PHÁT SINH CÓ", "ops": ["number"], "as": "Tiền"})
    assert rules == []
    assert issue and "Tiền" in issue
    # Có bước làm sạch mang giá trị sang cột mới thì hợp lệ, và cast nhắm vào cột MỚI.
    rules, issue = normalize_rules_or_issue(
        {"field": "PHÁT SINH CÓ", "ops": ["trim", "number"], "as": "Tiền"})
    assert issue is None
    assert rules == [
        {"type": "normalize", "field": "PHÁT SINH CÓ", "ops": ["trim"], "as": "Tiền"},
        {"type": "cast", "field": "Tiền", "to_type": "number"},
    ]


def test_cast_rule_makes_bank_text_amounts_arithmetic_ready():
    """Qua runtime THẬT: số tiền ngân hàng xuất ra dạng text (có dấu nháy Excel +
    dấu phân cách nghìn) thành float, nên derive trừ được."""
    import pandas as pd

    from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue
    from services.runtime.operations.transform import _apply_rule

    rules, _ = normalize_rules_or_issue(
        {"field": "PHÁT SINH CÓ", "ops": ["strip_apostrophe", "number"]})
    frame = pd.DataFrame({"PHÁT SINH CÓ": ["'55,200", "12,000", "780,000"]})
    for rule in rules:
        frame = _apply_rule(frame, rule, object())

    assert str(frame["PHÁT SINH CÓ"].dtype) == "float64"
    assert frame["PHÁT SINH CÓ"].tolist() == [55200.0, 12000.0, 780000.0]
    # Chính phép tính trước đây nổ 'int' - 'str'.
    assert (frame["PHÁT SINH CÓ"] - 55200).tolist() == [0.0, -43200.0, 724800.0]


def test_date_normalize_is_unchanged_by_the_number_split():
    """Chống hồi quy: tách op số ra không được ảnh hưởng lane ngày/chuỗi."""
    from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue

    rules, issue = normalize_rules_or_issue(
        {"field": "NGÀY HẠCH TOÁN", "ops": ["date"], "date_format": "dd/MM/yyyy"})
    assert issue is None
    assert rules == [{"type": "normalize", "field": "NGÀY HẠCH TOÁN",
                      "ops": ["date"], "date_format": "dd/MM/yyyy"}]
    # Không op nào nhận ra → vẫn refuse (map-or-refuse), không sinh op no-op.
    assert normalize_rules_or_issue({"field": "A", "ops": ["???"]})[0] == []


# ── D. đối soát dạng join phải được đọc FULL input, không cắt 5k ──────────────

def test_outer_join_is_recognised_as_a_reconciliation():
    """KILL lỗi D: đối soát viết bằng ``join(outer) → derive → filter`` (chính là thứ
    mapper dựng ra cho quy trình này) phải được nhận là đối soát.

    Outer join tồn tại ĐÚNG để giữ các dòng chỉ có một bên, nên nó là tín hiệu
    đối soát mạnh như op ``reconcile``. Trước fix chỉ op ``reconcile`` tường minh
    được nhận, nên chain này bị cắt 5.000 dòng/nguồn và gần như mọi dòng thành
    "lệch" giả — mà chính verdict dry-run này lại thoả cổng publish."""
    from services.api._intake_definition import (
        _op_is_outer_join, dry_run_row_cap, spec_is_reconciliation,
    )
    from services.api._intake_dry_run_read import DRY_RUN_ROW_CAP, RECONCILE_DRY_RUN_ROW_CAP

    assert _op_is_outer_join({"op": "join", "params": {"how": "outer"}})
    assert _op_is_outer_join({"kind": "merge", "params": {"mode": "join", "join_how": "outer"}})
    # Inner join KHÔNG phải đối soát (nó bỏ đúng các dòng lệch cần tìm).
    assert not _op_is_outer_join({"op": "join", "params": {"how": "inner"}})
    # ``merge{mode:'concat'}`` là fan-in của các upload, không phải join.
    assert not _op_is_outer_join({"kind": "merge", "params": {"mode": "concat"}})
    assert not _op_is_outer_join({"kind": "group", "params": {}})
    assert not _op_is_outer_join(None)

    # Cả trước khi confirm (intake.transforms) và sau khi confirm (definition).
    intake_spec = {"intake": {"transforms": [{"op": "join", "params": {"how": "outer"}}]}}
    assert spec_is_reconciliation(intake_spec)
    assert dry_run_row_cap(intake_spec) == RECONCILE_DRY_RUN_ROW_CAP

    definition = _two_source_definition()
    assert spec_is_reconciliation({"definition": definition})
    # Một chain không đối soát vẫn giữ cap 5k như cũ.
    assert dry_run_row_cap({"definition": {"steps": []}}) == DRY_RUN_ROW_CAP


def test_cap_rows_honours_the_reconciliation_cap():
    """``_cap_rows`` phải nhận cap được truyền vào — nếu vẫn cứng 5k thì việc đọc
    full input ở tầng trên bị vô hiệu ngay khi frame được thread xuống bước sau."""
    import pandas as pd

    from services.api._intake_dry_run_exec import _cap_rows
    from services.api._intake_dry_run_read import DRY_RUN_ROW_CAP

    frame = pd.DataFrame({"a": range(DRY_RUN_ROW_CAP + 500)})
    # Mặc định: giữ nguyên hành vi cũ.
    assert len(_cap_rows(frame)) == DRY_RUN_ROW_CAP
    # Có cap đối soát: không bị cắt…
    assert len(_cap_rows(frame, 200_000)) == len(frame)
    # …nhưng vẫn LÀ một cái chặn (join nhiều-nhiều không thể nổ vô hạn).
    assert len(_cap_rows(frame, 100)) == 100


def test_join_reconciliation_dry_run_reads_past_the_5k_slice():
    """Real-path: một đối soát join trên nguồn > 5.000 dòng phải chạy trên TOÀN BỘ
    dòng. Trước fix mọi bước sau upload đều đứng ở đúng 5.000."""
    from services.api._intake_dry_run import dry_run_for_session
    from services.api._intake_dry_run_read import DRY_RUN_ROW_CAP

    n = DRY_RUN_ROW_CAP + 600
    bank = _csv(["BÚT TOÁN", "NGÀY HẠCH TOÁN", "PHÁT SINH CÓ"],
                [[f"FT{i:06d}", "28/08/2026", str(1000 + i)] for i in range(n)])
    # Bravo khớp mọi bút toán trừ 3 dòng cuối, và lệch tiền ở đúng 1 dòng.
    bravo = _csv(["BankTransactionId", "DocDate", "DebitAmount"],
                 [[f"FT{i:06d}", "2026-08-27", str(1000 + i + (7 if i == 5 else 0))]
                  for i in range(n - 3)])
    spec = {
        "intake": _two_source_intake(),
        "mapped": _two_source_mapped(),
        "definition": _two_source_definition(),
    }
    files = [(f"{_BANK_SOURCE}.csv", bank), ("BravoMB 27.8.csv", bravo)]

    result = dry_run_for_session(spec, "frt", "Đối soát", files)

    assert result.get("ok"), result.get("issues")
    per_op = result["preview"]["per_op"]
    assert not [o for o in per_op if o.get("status") == "error"], per_op
    join = next(o for o in per_op if o.get("skill_id") == "transform_0_join")
    # Outer join trên TOÀN BỘ: n dòng khớp/chỉ-một-bên, KHÔNG phải 5.000.
    assert join["rows"] == n, f"bị cắt ở {join['rows']} dòng"
    assert join["rows"] > DRY_RUN_ROW_CAP
