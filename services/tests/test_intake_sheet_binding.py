"""Builder-side sheet binding (spec excel-multi-sheet-selection R-2/R-3/R-4/R-5/R-8/R-11, T-5).

Inventories mirror what the sample-columns slot stores (``[{name, index, visible}]``) for the
synthetic BRD-shaped workbook — no real file (OQ-5).
"""

import copy
import json

import pytest

from services.runtime.ai._intake_sheet_binding import (
    apply_portal_sheets,
    bind_source_sheets,
    build_ingest_producers,
    sheet_display_names,
)
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import example

TENANT = "fptshop"
OVERTIME_SHEETS = [
    {"name": "Danh bạ", "index": 0, "visible": True},
    {"name": "Tăng ca Tháng 8", "index": 1, "visible": True},
    {"name": "Biểu mẫu", "index": 2, "visible": True},
    {"name": "Tham số", "index": 3, "visible": False},
]


def _file_source(**extra):
    return {"name": "Tăng ca", "kind": "file", "auth": "none", "role": "input",
            "description": "tệp tăng ca", **extra}


# ── bind_source_sheets ────────────────────────────────────────────────────────


def test_multi_sheet_without_names_asks_user_with_visible_options_only():
    binding = bind_source_sheets(2, _file_source(), OVERTIME_SHEETS)
    assert binding.sheets == ()
    gap = binding.unresolved
    assert gap["kind"] == "sheet_choice" and gap["step_id"] == "S3" and gap["source_index"] == 2
    assert gap["transform_index"] == -1 and gap["field"] == "sheets" and gap["multi"] is True
    assert gap["options"] == ["Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu"]
    assert gap["pattern_suggestions"] == {"Tăng ca Tháng 8": "Tăng ca Tháng *"}


def test_single_visible_sheet_binds_automatically():
    inventory = [{"name": "Dữ liệu", "index": 0, "visible": True},
                 {"name": "Ẩn", "index": 1, "visible": False}]
    binding = bind_source_sheets(0, _file_source(), inventory)
    assert binding.sheets == (("Dữ liệu", None),) and binding.unresolved is None


def test_named_sheets_bind_loosely_in_user_order_with_valid_pattern_only():
    src = _file_source(sheets=["tăng ca tháng 8", "Danh ba"],
                       sheet_patterns={"tăng ca tháng 8": "Tăng ca Tháng *", "Danh ba": "Khác *"})
    binding = bind_source_sheets(0, src, OVERTIME_SHEETS)
    assert binding.unresolved is None
    assert binding.sheets == (("Tăng ca Tháng 8", "Tăng ca Tháng *"), ("Danh bạ", None))


@pytest.mark.parametrize("inventory, reason", [
    (OVERTIME_SHEETS, "not_found"),
    ([{"name": "Tổng hợp", "index": 0, "visible": True},
      {"name": "Tong hop", "index": 1, "visible": True}], "ambiguous"),
])
def test_unmatched_named_sheet_degrades_never_guesses(inventory, reason):
    requested = "Tổng hợp " if reason == "ambiguous" else "Chấm công"
    src = _file_source(sheets=["tong hop" if reason == "ambiguous" else requested])
    binding = bind_source_sheets(0, src, inventory)
    assert binding.sheets == ()
    assert binding.unresolved["reason"] == reason


def test_without_inventory_named_sheets_are_kept_and_unnamed_is_legacy():
    assert bind_source_sheets(0, _file_source(sheets=["Danh bạ"]), None).sheets == (("Danh bạ", None),)
    assert bind_source_sheets(0, _file_source(), None) == bind_source_sheets(0, _file_source(), [])
    assert bind_source_sheets(0, _file_source(), None).unresolved is None


def test_document_source_is_never_sheet_bound():
    src = _file_source(content_kind="document", sheets=["Danh bạ"])
    assert bind_source_sheets(0, src, OVERTIME_SHEETS).sheets == ()


# ── producers ─────────────────────────────────────────────────────────────────


def test_ingest_producers_share_one_upload_and_read_one_sheet_each():
    sheets = (("Danh bạ", None), ("Tăng ca Tháng 8", "Tăng ca Tháng *"))
    producers = build_ingest_producers(0, _file_source(), sheets)
    uploads = [spec["inputs"][0] for spec, _ in producers]
    assert {u["name"] for u in uploads} == {"tang_ca_upload"}
    assert [(u["sheet"], u.get("sheet_pattern")) for u in uploads] == [
        ("Danh bạ", None), ("Tăng ca Tháng 8", "Tăng ca Tháng *")]
    ids = [spec["skill_id"] for spec, _ in producers]
    assert len(set(ids)) == 2 and all(i.startswith("tang_ca_") for i in ids)
    assert sheet_display_names(_file_source(), sheets, 2) == ["Tăng ca · Danh bạ", "Tăng ca · Tăng ca Tháng 8"]


def test_single_sheet_ingest_keeps_historic_ids():
    (spec, node), = build_ingest_producers(0, _file_source(), (("Danh bạ", None),))
    assert spec["skill_id"] == "tang_ca" and node["id"] == "tang_ca"
    assert spec["inputs"][0]["sheet"] == "Danh bạ"


def test_portal_sheets_become_ops_of_one_skill_named_by_op_id():
    spec = {"operations": [{"id": "op_fetch_x", "kind": "fetch",
                            "params": {"source": "recording", "recording_id": "rec_1"}}],
            "outputs": [{"name": "x_data", "type": "table"}]}
    apply_portal_sheets(spec, (("A 1", None), ("B", None)))
    assert [op["params"]["sheet"] for op in spec["operations"]] == ["A 1", "B"]
    assert {op["params"]["recording_id"] for op in spec["operations"]} == {"rec_1"}
    assert [o["name"] for o in spec["outputs"]] == [op["id"] for op in spec["operations"]]


# ── build_from_mapped integration ─────────────────────────────────────────────


def _example_with_file_source():
    intake = example()
    index = next(i for i, s in enumerate(intake["sources"])
                 if s.get("kind") == "file" and s.get("role") != "output")
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    return intake, mapped, index


def test_build_without_sheets_is_byte_identical():
    intake, mapped, _ = _example_with_file_source()
    before = build_from_mapped(copy.deepcopy(intake), mapped, tenant_id=TENANT, name="T")
    after = build_from_mapped(copy.deepcopy(intake), mapped, tenant_id=TENANT, name="T", source_sheets={})
    assert json.dumps(before, sort_keys=True, ensure_ascii=False) == \
        json.dumps(after, sort_keys=True, ensure_ascii=False)


def test_build_multi_sheet_file_source_emits_sheet_choice_and_blocks_nothing_else():
    intake, mapped, index = _example_with_file_source()
    name = intake["sources"][index]["name"]
    result = build_from_mapped(intake, mapped, tenant_id=TENANT, name="T",
                               source_sheets={name: OVERTIME_SHEETS})
    gaps = [g for g in result["unresolved"] if g["kind"] == "sheet_choice"]
    assert len(gaps) == 1 and gaps[0]["source_index"] == index


def test_build_bound_sheet_lands_on_ingest_upload_input():
    intake, mapped, index = _example_with_file_source()
    intake["sources"][index]["sheets"] = ["Tăng ca Tháng 8"]
    name = intake["sources"][index]["name"]
    result = build_from_mapped(intake, mapped, tenant_id=TENANT, name="T",
                               source_sheets={name: OVERTIME_SHEETS})
    assert result["ok"], result.get("issues")
    assert not [g for g in result["unresolved"] if g["kind"] == "sheet_choice"]
    uploads = [inp for step in result["definition"]["steps"]
               for inp in ((step.get("config") or {}).get("skill_spec") or {}).get("inputs") or []
               if inp.get("source") == "upload"]
    assert [u.get("sheet") for u in uploads if u.get("sheet")] == ["Tăng ca Tháng 8"]


# ── Cột của slot khi workbook được sample TRƯỚC lúc chọn sheet ────────────────
# Phát hiện bằng manual test trên session thật (ts_f536206c0e00): user upload workbook
# 2 sheet ⇒ slot lưu `columns: []` + `sheet_columns` (R-3, reader không đoán sheet); user
# chọn sheet ở panel ⇒ pick ghi vào `intake.sources[i].sheets`. Nhưng mọi consumer cột vẫn
# đọc `columns` rỗng ⇒ gate fidelity KHÔNG phán được (op `<UNKNOWN>` lọt), from_ref inference
# mất source, và gate ACTIVATE báo "chưa tải tệp mẫu" cho tệp user ĐÃ tải.

def _spec_sampled_before_pick(chosen: "list[str]") -> dict:
    return {
        "intake": {"sources": [
            {"name": "File giao dịch", "kind": "file", "role": "input", "sheets": chosen},
        ]},
        "sample_columns": {"intake:File giao dịch": {
            "__slot__": "intake:File giao dịch",
            "columns": [],          # union cấp slot — cũng rỗng vì file chưa có cột
            "files": [{
            "filename": "bang_ke.xlsx",
            "columns": [],          # sampled trước khi chọn sheet
            "sheet_used": None,
            "sheets": [{"name": "Thông tin giao dịch"}, {"name": "Trang tính1"}],
            "sheet_columns": {
                "Thông tin giao dịch": ["Mã GD", "Ngày", "Số tiền"],
                "Trang tính1": ["A", "B"],
            },
        }]}},
    }


def test_slot_columns_resolve_from_the_chosen_sheet():
    from services.api._intake_column_gate import (
        known_sample_columns,
        promote_sheet_columns,
        sample_columns_by_source,
    )

    spec = _spec_sampled_before_pick(["Thông tin giao dịch"])
    assert known_sample_columns(spec) == ["Mã GD", "Ngày", "Số tiền"]
    assert sample_columns_by_source(spec) == {"File giao dịch": ["Mã GD", "Ngày", "Số tiền"]}
    promoted = promote_sheet_columns(spec)
    slot = promoted["sample_columns"]["intake:File giao dịch"]
    entry = slot["files"][0]
    assert entry["columns"] == ["Mã GD", "Ngày", "Số tiền"]
    assert entry["sheet_used"] == "Thông tin giao dịch"
    # Slot-level ``columns`` (union of files) is what the FE column autocomplete reads via
    # ``useSlotSamples`` — without rebuilding it the UI shows "Tải tệp mẫu để lấy danh sách
    # cột" right next to a file it already reports as "9 cột".
    assert slot["columns"] == ["Mã GD", "Ngày", "Số tiền"]
    # KHÔNG mutate input (read-path projection)
    assert spec["sample_columns"]["intake:File giao dịch"]["files"][0]["columns"] == []


def test_slot_columns_stay_empty_until_a_sheet_is_chosen():
    """R-3: chưa chọn sheet thì KHÔNG được đoán — cột phải vẫn rỗng, gate vẫn chặn."""
    from services.api._intake_column_gate import known_sample_columns, promote_sheet_columns

    spec = _spec_sampled_before_pick([])
    assert known_sample_columns(spec) == []
    assert promote_sheet_columns(spec) is spec  # không có gì để promote


def test_phantom_column_gate_works_once_the_sheet_is_chosen():
    """Hệ quả chính: gate cột chỉ phán được khi biết header. Trước fix, `columns` rỗng ⇒
    `column_fidelity_issue` trả (None, []) ⇒ một op tham chiếu cột KHÔNG tồn tại vẫn qua."""
    from services.api._intake_column_gate import apply_column_gate, column_fidelity_issue

    spec = _spec_sampled_before_pick(["Thông tin giao dịch"])
    spec["intake"]["transforms"] = [
        {"op": "group", "from_ref": "File giao dịch",
         "params": {"by": ["Cột không tồn tại"], "agg": {"Số tiền": "sum"}}},
    ]
    issue, missing = column_fidelity_issue(spec)
    assert missing == ["Cột không tồn tại"], "phải bắt được cột ảo"
    assert issue and "Cột không tồn tại" in issue
    gated = apply_column_gate({"ok": True, "issues": []}, spec)
    assert gated["ok"] is False, "readiness phải bị chặn"


# ── Chọn sheet NGAY sau khi upload, không cần upload lại (R-2) ────────────────

def test_apply_sheet_choice_sets_columns_and_mirrors_onto_the_source():
    """Header của mọi sheet đã nằm trong session ⇒ đổi sheet không cần bytes. Lựa chọn phải
    ghi vào CẢ HAI nơi sở hữu nó: `intake.sources[i].sheets` (builder bind từ đây) và slot
    (`columns` + `sheet_used` — picker cột đọc từ đây)."""
    from services.api._intake_column_gate import apply_sheet_choice, known_sample_columns

    spec = _spec_sampled_before_pick([])
    new_spec, error = apply_sheet_choice(spec, "intake:File giao dịch", "Thông tin giao dịch")
    assert error is None
    slot = new_spec["sample_columns"]["intake:File giao dịch"]
    assert slot["columns"] == ["Mã GD", "Ngày", "Số tiền"]
    assert slot["files"][0]["sheet_used"] == "Thông tin giao dịch"
    assert new_spec["intake"]["sources"][0]["sheets"] == ["Thông tin giao dịch"]
    assert known_sample_columns(new_spec) == ["Mã GD", "Ngày", "Số tiền"]
    # input không bị mutate
    assert spec["sample_columns"]["intake:File giao dịch"]["columns"] == []


def test_apply_sheet_choice_can_switch_to_another_sheet():
    """Đổi sheet lần hai phải thay cột, không cộng dồn cột của sheet cũ."""
    from services.api._intake_column_gate import apply_sheet_choice

    spec, _ = apply_sheet_choice(
        _spec_sampled_before_pick([]), "intake:File giao dịch", "Thông tin giao dịch")
    spec2, error = apply_sheet_choice(spec, "intake:File giao dịch", "Trang tính1")
    assert error is None
    assert spec2["sample_columns"]["intake:File giao dịch"]["columns"] == ["A", "B"]
    assert spec2["intake"]["sources"][0]["sheets"] == ["Trang tính1"]


@pytest.mark.parametrize(
    "slot_key, sheet, expect",
    [
        ("intake:Không có nguồn", "Thông tin giao dịch", "không có tệp mẫu"),
        ("intake:File giao dịch", "Sheet lạ", "không có trong tệp mẫu"),
    ],
)
def test_apply_sheet_choice_fails_loud(slot_key, sheet, expect):
    """Slot/sheet không resolve được ⇒ lý do rõ ràng (caller map thành 400), KHÔNG no-op
    im lặng và KHÔNG đoán sheet khác."""
    from services.api._intake_column_gate import apply_sheet_choice

    _spec, error = apply_sheet_choice(_spec_sampled_before_pick([]), slot_key, sheet)
    assert error and expect in error


# ── TD-0187: the sheet lane never drops or degrades silently ─────────────────────────


def test_inventory_entry_with_a_non_integer_index_is_skipped_not_a_crash(caplog):
    from services.runtime.ai._intake_sheet_binding import bind_source_sheets

    inventory = [{"name": "T09", "index": "abc", "visible": True},
                 {"name": "Data", "index": 1, "visible": True}]
    with caplog.at_level("WARNING", logger="agentos.runtime.intake_sheet_binding"):
        binding = bind_source_sheets(0, {"name": "Sổ", "sheets": []}, inventory)
    assert binding.sheets == (("Data", None),)  # only the well-formed sheet remains
    assert "non-integer index" in caplog.text


def test_a_pattern_that_misses_its_own_sheet_is_dropped_loudly(caplog):
    from services.runtime.ai._intake_sheet_binding import bind_source_sheets

    inventory = [{"name": "T09", "index": 0, "visible": True}]
    source = {"name": "Sổ", "sheets": ["T09"], "sheet_patterns": {"T09": "Q*"}}
    with caplog.at_level("WARNING", logger="agentos.runtime.intake_sheet_binding"):
        binding = bind_source_sheets(0, source, inventory)
    assert binding.sheets == (("T09", None),)
    assert "pattern dropped" in caplog.text


def test_display_names_degrade_is_logged(caplog):
    from services.runtime.ai._intake_sheet_binding import sheet_display_names

    with caplog.at_level("WARNING", logger="agentos.runtime.intake_sheet_binding"):
        names = sheet_display_names({"name": "Sổ"}, (("A", None),), 2)
    assert names == ["Sổ", "Sổ"]
    assert "bound sheets" in caplog.text
