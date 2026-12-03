"""#2389 — wf_ams_inc_02_2 1.2.8 (spec ams-inc-02-2-aegis AD-30, owner 2026-11-30 item 69):
Rules 1–5 verified directly through the real ``derive_column`` + ``ExprEngine`` path.

* Rule 1 (PIM): value is always ``value``; ``name`` is unit ONLY when ``unit`` is non-empty AND
  ``name`` is a valid unit label; NEVER display numeric ``unit`` codes (e.g. "47", "46");
  fallback to ``name`` ONLY when both ``value`` and ``unit`` are empty. Same rule on SKU & UPC,
  preserving the no-duplicate-unit guard.
* Rule 2 (Web): compare ONLY against the rendered string (``displayValue``, fallback ``value``
  only if blank, then append ``unit``). Drop "match value OR displayValue". Preserve numeric 0,
  booleans (True/False -> Có/Không), and arrays as estore FE renders them.
* Rule 3 (PIM trailing paren unit): e.g. "Thời gian bảo hành (tháng)" matches ONLY when number
  AND unit equal; arbitrary parenthetical text is never treated as a unit.
* Rule 4 (both_empty): omitted from rows, comment wiki_table, evidence PNG, ok_summary, and all
  totals; one-sided fe_missing / be_missing remain. Asking a single both_empty spec produces one
  short sentence with no empty table and no empty PNG.
* Rule 5 (honest scope): "Requester báo" lists ONLY terms literally in the ticket; workflow
  expansion goes in "Phạm vi đối chiếu (quy trình mở rộng)"; totals never say "requester nêu";
  "RAM, ổ cứng" never pulls "Bộ nhớ" from Đồ họa.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2389_inc022_rules import NOTE, STEPS, _cmp, _derive


def _pair_cmp(
    pim_attrs: list[dict],
    web_attrs: list[dict],
    *,
    upc_attrs: list[dict] | None = None,
    text_no_link: str = "",
    group_name: str = "Thông số",
) -> dict:
    return _cmp(
        text_no_link=text_no_link,
        fe_item={"skuCode": "99022001", "groups": [{"groupName": group_name, "attributes": web_attrs}]},
        sku_item={"sku": "99022001", "attributeValues": pim_attrs},
        upc_item={"attributeValues": upc_attrs or []},
        tpl_items=None,
    )


def test_rule1_pim_value_unit_name_rules_on_sku_and_upc():
    """Rule 1 (AD-30, 1.2.8): PIM value is ``value``; ``name`` is unit ONLY when ``unit`` is non-empty and
    ``name`` is a valid unit label; NEVER display numeric unit code; fallback to ``name`` ONLY when both
    value and unit are empty. Applies identically to SKU and UPC rows; preserves no-duplicate-unit guard."""
    pim_sku = [
        {"propertyName": "Wattage", "propertyDisplayName": "Công suất", "value": "70 W", "name": "Trash", "unit": None},
        {"propertyName": "Size", "propertyDisplayName": "Kích thước", "value": "290 x 400 x 1000 mm", "name": None, "unit": "47"},
        {"propertyName": "LaptopSize", "propertyDisplayName": "Kích thước máy", "value": "1.55 x 31.26 x 22.12 cm", "name": "", "unit": "46"},
        {"propertyName": "SSDType", "propertyDisplayName": "Kiểu SSD", "value": "1 Hãng không công bố", "name": "1", "unit": None},
        {"propertyName": "Material", "propertyDisplayName": "Chất liệu", "value": "Khung máy: Nhôm Aluminium", "name": "Khung máy:", "unit": None},
        {"propertyName": "CoarseCore", "propertyDisplayName": "Lõi lọc thô", "value": "Lõi 1: PP 5 micron SX tại Việt Nam", "name": "Lõi 1: PP 5 micron", "unit": None},
        {"propertyName": "Color", "propertyDisplayName": "Màu sắc", "value": "Đen", "name": "#101828", "unit": None},
        {"propertyName": "ssdCapacity", "propertyDisplayName": "Dung lượng SSD", "value": "512", "name": "GB", "unit": "63"},
        {"propertyName": "ramDupGuard", "propertyDisplayName": "RAM", "value": "16 GB", "name": "GB", "unit": "63"},
        {"propertyName": "fallbackName", "propertyDisplayName": "Nhãn dự phòng", "value": "", "name": "Việt Nam", "unit": None},
        {"propertyName": "emptyWithUnit", "propertyDisplayName": "Trống có unit", "value": "", "name": "GB", "unit": "63"},
        {"propertyName": "numNameWithUnit", "propertyDisplayName": "Unit số", "value": "500", "name": "47", "unit": "47"},
    ]
    pim_upc = [
        {"propertyName": "upcWattage", "propertyDisplayName": "Công suất UPC", "value": "70 W", "name": "Lạnh:", "unit": None, "productUnitId": 0},
        {"propertyName": "upcSize", "propertyDisplayName": "Kích thước UPC", "value": "290 x 400 x 1000 mm", "name": None, "unit": "47", "productUnitId": 0},
        {"propertyName": "upcWeight", "propertyDisplayName": "Trọng lượng UPC", "value": "33", "name": "kg", "unit": "57", "productUnitId": 0},
        {"propertyName": "upcFallback", "propertyDisplayName": "Fallback UPC", "value": None, "name": "Hàn Quốc", "unit": None, "productUnitId": 0},
    ]
    web = [
        {"propertyName": "Wattage", "displayName": "Công suất", "unit": None, "values": [{"value": "70 W", "displayValue": "70 W"}]},
        {"propertyName": "Size", "displayName": "Kích thước", "unit": None, "values": [{"value": "290 x 400 x 1000 mm", "displayValue": "290 x 400 x 1000 mm"}]},
        {"propertyName": "LaptopSize", "displayName": "Kích thước máy", "unit": None, "values": [{"value": "1.55 x 31.26 x 22.12 cm", "displayValue": "1.55 x 31.26 x 22.12 cm"}]},
        {"propertyName": "SSDType", "displayName": "Loại SSD", "unit": None, "values": [{"value": "1 Hãng không công bố", "displayValue": "1 Hãng không công bố"}]},
        {"propertyName": "Material", "displayName": "Chất liệu", "unit": None, "values": [{"value": "Khung máy: Nhôm Aluminium", "displayValue": "Khung máy: Nhôm Aluminium"}]},
        {"propertyName": "CoarseCore", "displayName": "Lõi lọc thô", "unit": None, "values": [{"value": "Lõi 1: PP 5 micron SX tại Việt Nam", "displayValue": "Lõi 1: PP 5 micron SX tại Việt Nam"}]},
        {"propertyName": "Color", "displayName": "Màu sắc", "unit": None, "values": [{"value": "Đen", "displayValue": "Đen"}]},
        {"propertyName": "ssdCapacity", "displayName": "Dung lượng SSD", "unit": None, "values": [{"value": "512", "displayValue": "512 "}]},
        {"propertyName": "ramDupGuard", "displayName": "RAM", "unit": None, "values": [{"value": "16 GB", "displayValue": "16 GB"}]},
        {"propertyName": "fallbackName", "displayName": "Nhãn dự phòng", "unit": None, "values": [{"value": "Việt Nam", "displayValue": "Việt Nam"}]},
        {"propertyName": "emptyWithUnit", "displayName": "Trống có unit", "unit": None, "values": []},
        {"propertyName": "numNameWithUnit", "displayName": "Unit số", "unit": None, "values": [{"value": "500", "displayValue": "500"}]},
        {"propertyName": "upcWattage", "displayName": "Công suất UPC", "unit": None, "values": [{"value": "70 W", "displayValue": "70 W"}]},
        {"propertyName": "upcSize", "displayName": "Kích thước UPC", "unit": None, "values": [{"value": "290 x 400 x 1000 mm", "displayValue": "290 x 400 x 1000 mm"}]},
        {"propertyName": "upcWeight", "displayName": "Trọng lượng UPC", "unit": None, "values": [{"value": "33", "displayValue": "33 kg"}]},
        {"propertyName": "upcFallback", "displayName": "Fallback UPC", "unit": None, "values": [{"value": "Hàn Quốc", "displayValue": "Hàn Quốc"}]},
    ]
    got = _pair_cmp(pim_sku, web, upc_attrs=pim_upc)
    by = {r["p"]: (r["pim"], r["state"]) for r in got["rows"]}
    assert by["wattage"] == ("70 W", "ok")
    assert by["size"] == ("290 x 400 x 1000 mm", "ok")
    assert by["laptopsize"] == ("1.55 x 31.26 x 22.12 cm", "ok")
    assert by["ssdtype"] == ("1 Hãng không công bố", "ok")
    assert by["material"] == ("Khung máy: Nhôm Aluminium", "ok")
    assert by["coarsecore"] == ("Lõi 1: PP 5 micron SX tại Việt Nam", "ok")
    assert by["color"] == ("Đen", "ok")
    assert by["ssdcapacity"] == ("512 GB", "missing_unit")
    assert by["ramdupguard"] == ("16 GB", "ok")
    assert by["fallbackname"] == ("Việt Nam", "ok")
    assert "emptywithunit" not in by          # value="" + unit="63" must NOT treat "GB" as value -> both_empty -> dropped
    assert by["numnamewithunit"] == ("500", "ok")
    assert by["upcwattage"] == ("70 W", "ok")
    assert by["upcsize"] == ("290 x 400 x 1000 mm", "ok")
    assert by["upcweight"] == ("33 kg", "ok")
    assert by["upcfallback"] == ("Hàn Quốc", "ok")


def test_rule2_web_display_only_zero_bool_and_arrays():
    """Rule 2 (AD-30, 1.2.8): compare ONLY against Web display string (displayValue, fallback value only if blank,
    then append unit); drop 'match value OR displayValue'; handle 0, true/false, and arrays like estore FE."""
    pim = [
        {"propertyName": "p1", "propertyDisplayName": "P1", "value": "512", "name": "", "unit": None},
        {"propertyName": "p2", "propertyDisplayName": "P2", "value": "512", "name": "GB", "unit": "63"},
        {"propertyName": "p3", "propertyDisplayName": "P3", "value": "512", "name": "GB", "unit": "63"},
        {"propertyName": "p4", "propertyDisplayName": "P4", "value": "512", "name": "GB", "unit": "63"},
        {"propertyName": "p5", "propertyDisplayName": "P5", "value": "512", "name": "GB", "unit": "63"},
        {"propertyName": "zeroSlot", "propertyDisplayName": "Số khe", "value": "0", "name": None, "unit": None},
        {"propertyName": "zeroUnit", "propertyDisplayName": "Độ lệch", "value": "0", "name": "mm", "unit": "47"},
        {"propertyName": "flagTrue", "propertyDisplayName": "Hỗ trợ", "value": "Có", "name": None, "unit": None},
        {"propertyName": "flagFalse", "propertyDisplayName": "Kháng nước", "value": "Không", "name": None, "unit": None},
        {"propertyName": "bitTrueOk", "propertyDisplayName": "Thông báo LED", "value": "1", "name": None, "unit": None},
        {"propertyName": "bitFalseOk", "propertyDisplayName": "Đèn nền", "value": "0", "name": None, "unit": None},
        {"propertyName": "bitTrueMis", "propertyDisplayName": "Cảnh báo", "value": "1", "name": None, "unit": None},
        {"propertyName": "arrSpec", "propertyDisplayName": "Mảng", "value": "A", "name": None, "unit": None},
        {"propertyName": "arrSpec", "propertyDisplayName": "Mảng", "value": "B", "name": None, "unit": None},
    ]
    web = [
        # displayValue != value: PIM "512" vs Web display "512 GB" (value="512") MUST be value_mismatch (no OR-match)
        {"propertyName": "p1", "displayName": "P1", "unit": None, "values": [{"value": "512", "displayValue": "512 GB"}]},
        # displayValue != value: PIM "512 GB" vs Web display "512" (value="512 GB") MUST be missing_unit
        {"propertyName": "p2", "displayName": "P2", "unit": None, "values": [{"value": "512 GB", "displayValue": "512"}]},
        # unit=null but displayValue="512 GB" -> ok (unit=null does NOT mean missing unit)
        {"propertyName": "p3", "displayName": "P3", "unit": None, "values": [{"value": "512", "displayValue": "512 GB"}]},
        # duplicate unit still detected
        {"propertyName": "p4", "displayName": "P4", "unit": "GB", "values": [{"value": "512", "displayValue": "512 GB"}]},
        # blank displayValue falls back to value + unit
        {"propertyName": "p5", "displayName": "P5", "unit": "GB", "values": [{"value": "512", "displayValue": "   "}]},
        # numeric 0 preserved (not dropped as falsy)
        {"propertyName": "zeroSlot", "displayName": "Số khe", "unit": None, "values": [{"value": 0, "displayValue": 0}]},
        {"propertyName": "zeroUnit", "displayName": "Độ lệch", "unit": "mm", "values": [{"value": 0, "displayValue": 0}]},
        # boolean true / false -> Có / Không (and PIM Bit 1/0 parity like real CI ledFlashAlert)
        {"propertyName": "flagTrue", "displayName": "Hỗ trợ", "unit": None, "values": [{"value": True, "displayValue": True}]},
        {"propertyName": "flagFalse", "displayName": "Kháng nước", "unit": None, "values": [{"value": False, "displayValue": False}]},
        {"propertyName": "bitTrueOk", "displayName": "Thông báo LED", "unit": None, "values": [{"value": "true", "displayValue": "true"}]},
        {"propertyName": "bitFalseOk", "displayName": "Đèn nền", "unit": None, "values": [{"value": "false", "displayValue": "false"}]},
        {"propertyName": "bitTrueMis", "displayName": "Cảnh báo", "unit": None, "values": [{"value": "false", "displayValue": "false"}]},
        # array inside displayValue
        {"propertyName": "arrSpec", "displayName": "Mảng", "unit": None, "values": [{"value": ["X"], "displayValue": ["A", "B"]}]},
    ]
    got = _pair_cmp(pim, web)
    by = {r["p"]: (r["fe"], r["state"]) for r in got["rows"]}
    assert by["p1"] == ("512 GB", "value_mismatch")
    assert by["p2"] == ("512", "missing_unit")
    assert by["p3"] == ("512 GB", "ok")
    assert by["p4"] == ("512 GB GB", "duplicate_unit")
    assert by["p5"] == ("512 GB", "ok")
    assert by["zeroslot"] == ("0", "ok")
    assert by["zerounit"] == ("0 mm", "ok")
    assert by["flagtrue"] == ("Có", "ok")
    assert by["flagfalse"] == ("Không", "ok")
    assert by["bittrueok"] == ("Có", "ok")
    assert by["bitfalseok"] == ("Không", "ok")
    assert by["bittruemis"] == ("Không", "value_mismatch")
    assert by["arrspec"] == ("A, B", "ok")


def test_rule3_pim_paren_unit_label_matching_and_non_units():
    """Rule 3 (AD-30, 1.2.8): PIM label ending in '(<unit>)' matches ONLY when number AND unit both equal;
    arbitrary parenthetical text is NOT treated as a unit."""
    pim = [
        {"propertyName": "wOk", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "24", "name": None, "unit": None},
        {"propertyName": "wBaked", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "12", "name": None, "unit": None},
        {"propertyName": "wDiffNum", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "24", "name": None, "unit": None},
        {"propertyName": "wDiffUnit", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "24", "name": None, "unit": None},
        {"propertyName": "wMissUnit", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "24", "name": None, "unit": None},
        {"propertyName": "wBothParen", "propertyDisplayName": "Thời gian bảo hành (tháng)", "value": "24", "name": None, "unit": None},
        {"propertyName": "nonUnitMax", "propertyDisplayName": "Số khe (tối đa)", "value": "2", "name": None, "unit": None},
        {"propertyName": "nonUnitOnboard", "propertyDisplayName": "RAM (onboard)", "value": "1", "name": None, "unit": None},
        {"propertyName": "nonUnitPrint", "propertyDisplayName": "Tốc độ (in)", "value": "10", "name": None, "unit": None},
    ]
    web = [
        {"propertyName": "wOk", "displayName": "Thời gian bảo hành", "unit": "tháng", "values": [{"value": "24", "displayValue": "24"}]},
        {"propertyName": "wBaked", "displayName": "Thời gian bảo hành", "unit": None, "values": [{"value": "12", "displayValue": "12 tháng"}]},
        {"propertyName": "wDiffNum", "displayName": "Thời gian bảo hành", "unit": "tháng", "values": [{"value": "12", "displayValue": "12"}]},
        {"propertyName": "wDiffUnit", "displayName": "Thời gian bảo hành", "unit": "năm", "values": [{"value": "24", "displayValue": "24"}]},
        {"propertyName": "wMissUnit", "displayName": "Thời gian bảo hành", "unit": None, "values": [{"value": "24", "displayValue": "24"}]},
        {"propertyName": "wBothParen", "displayName": "Thời gian bảo hành (tháng)", "unit": None, "values": [{"value": "24", "displayValue": "24"}]},
        {"propertyName": "nonUnitMax", "displayName": "Số khe", "unit": None, "values": [{"value": "2", "displayValue": "2"}]},
        {"propertyName": "nonUnitOnboard", "displayName": "RAM", "unit": None, "values": [{"value": "1", "displayValue": "1"}]},
        {"propertyName": "nonUnitPrint", "displayName": "Tốc độ", "unit": None, "values": [{"value": "10", "displayValue": "10"}]},
    ]
    got = _pair_cmp(pim, web)
    by = {r["p"]: (r["pim"], r["state"]) for r in got["rows"]}
    assert by["wok"] == ("24 (tháng)", "ok")
    assert by["wbaked"] == ("12 (tháng)", "ok")
    assert by["wdiffnum"][1] == "value_mismatch"
    assert by["wdiffunit"][1] == "value_mismatch"
    assert by["wmissunit"][1] == "missing_unit"
    assert by["wbothparen"][1] == "ok"
    assert by["nonunitmax"] == ("2", "ok")
    assert by["nonunitonboard"] == ("1", "ok")
    assert by["nonunitprint"] == ("10", "ok")


def test_rule4_both_empty_omitted_and_single_empty_short_sentence():
    """Rule 4 (AD-30, 1.2.8): both_empty is omitted from rows, comment, evidence, ok_summary, and totals;
    fe_missing & be_missing stay; asking 1 both_empty spec emits a short sentence with no empty table or PNG."""
    pim = [
        {"propertyName": "ramCap", "propertyDisplayName": "Dung lượng RAM", "value": "16", "name": "GB", "unit": "63"},
        {"propertyName": "ramEmpty", "propertyDisplayName": "Tốc độ RAM", "value": "", "name": "", "unit": None},
        {"propertyName": "ramFeMiss", "propertyDisplayName": "Số khe RAM", "value": "2", "name": None, "unit": None},
    ]
    web = [
        {"propertyName": "ramCap", "displayName": "Dung lượng RAM", "unit": None, "values": [{"value": "16 GB", "displayValue": "16 GB"}]},
        {"propertyName": "ramEmpty", "displayName": "Tốc độ RAM", "unit": None, "values": []},
        {"propertyName": "ramFeMiss", "displayName": "Số khe RAM", "unit": None, "values": []},
        {"propertyName": "ramBeMiss", "displayName": "Chuẩn RAM", "unit": None, "values": [{"value": "DDR5", "displayValue": "DDR5"}]},
    ]
    mixed = _pair_cmp(pim, web, text_no_link="sai thong so ram", group_name="RAM")
    assert [r["p"] for r in mixed["rows"]] == ["ramcap", "ramfemiss", "rambemiss"]
    assert {r["p"]: r["state"] for r in mixed["rows"]} == {
        "ramcap": "ok", "ramfemiss": "fe_missing", "rambemiss": "be_missing",
    }
    assert mixed["n_compared"] == 3 and mixed["n_ok"] == 1 and mixed["n_mismatch"] == 2 and mixed["n_both_empty"] == 0
    assert "Tốc độ RAM" not in mixed["wiki_table"] and "Tốc độ RAM" not in mixed["ok_names"]
    assert "cả hai chưa có" not in mixed["summary_line"].lower()

    # Single spec asked where BOTH sides are empty -> 1 short sentence, no empty table, no evidence PNG
    only_empty = _pair_cmp(
        [{"propertyName": "ramSpeed", "propertyDisplayName": "Tốc độ RAM", "value": "", "name": "", "unit": None}],
        [{"propertyName": "ramSpeed", "displayName": "Tốc độ RAM", "unit": None, "values": []}],
        text_no_link="thieu toc do ram", group_name="RAM",
    )
    assert only_empty["rows"] == [] and only_empty["n_compared"] == 0 and only_empty["wiki_table"] == ""
    assert only_empty["has_checked_result"] is True and only_empty["both_empty_named_names"] == ["Tốc độ RAM"]
    assert "n_compared > 0" in STEPS["s03c_evidence"]["guard"]
    note = _derive("s03d_ticket_note", {
        **NOTE, "check_id": "spec_match", "n_compared": 0, "n_mismatch": 0, "named_rows_n": 0,
        "wiki_table": "", "summary_line": "", "ok_lines": [], "ok_names": "",
        "reported_summary": "Tốc độ RAM", "expanded_scope": "",
        "both_empty_named_text": "Tốc độ RAM", "n_both_empty_named": 1,
        "evidence_filename": "inc-02-2-evidence-run_001.png",
    })
    assert note["evidence_files"] == [] and note["ok_summary"] == ""
    assert "||Thông số||" not in note["reply_cause"]
    assert "Tốc độ RAM" in note["reply_result"] and "chưa có dữ liệu" in note["reply_cause"]


def test_rule5_honest_requester_summary_and_no_graphics_memory_bleed():
    """Rule 5 (AD-30, 1.2.8): 'RAM, ổ cứng' must NOT pull 'Bộ nhớ' from Đồ họa; 'Requester báo' states only
    ticket terms, expanded specs go in a separate section, and totals never say 'requester nêu'."""
    got = _cmp(
        text_no_link="trang chi tiet san pham tren web fptshop thieu thong so ky thuat (ram, o cung) so voi pim",
        fe_item={"skuCode": "00905860", "groups": [
            {"groupName": "Đồ họa", "attributes": [
                {"propertyName": "CardOnboardMemory", "displayName": "Bộ nhớ", "unit": None, "values": []},
                {"propertyName": "CardDiscreteGraphicsMemory", "displayName": "Bộ nhớ", "unit": None, "values": []},
            ]},
            {"groupName": "RAM", "attributes": [
                {"propertyName": "ram", "displayName": "Dung lượng RAM", "unit": None, "values": [{"value": "36 GB", "displayValue": "36 GB"}]},
            ]},
            {"groupName": "Lưu trữ", "attributes": [
                {"propertyName": "SSDType", "displayName": "Loại SSD", "unit": None, "values": [{"value": "1 Hãng không công bố", "displayValue": "1 Hãng không công bố"}]},
                {"propertyName": "ssdCapacity", "displayName": "Dung lượng SSD", "unit": None, "values": [{"value": "512", "displayValue": "512 "}]},
            ]},
        ]},
        sku_item={"sku": "00905860", "attributeValues": [
            {"propertyName": "ram", "propertyDisplayName": "Dung lượng RAM", "value": "36 GB", "name": "36 GB", "unit": None},
            {"propertyName": "SSDType", "propertyDisplayName": "Kiểu SSD", "value": "1 Hãng không công bố", "name": "1", "unit": None},
            {"propertyName": "ssdCapacity", "propertyDisplayName": "Dung lượng SSD", "value": "512", "name": "GB", "unit": "63"},
        ]},
        upc_item={"attributeValues": []}, tpl_items=None,
    )
    assert "cardonboardmemory" not in got["named_props"]
    assert "carddiscretegraphicsmemory" not in got["named_props"]
    assert got["named_props"] == ["ram", "ssdtype", "ssdcapacity"]
    assert got["reported_summary"] == "RAM, ổ cứng"
    assert got["expanded_scope"] == "nhóm RAM, Lưu trữ"
    assert "requester nêu" not in got["summary_line"]
    assert "Đã đối chiếu 3 thông số: 2 khớp, 1 lệch." == got["summary_line"]
    note = _derive("s03d_ticket_note", {
        **NOTE, "check_id": "spec_mismatch", "sku_label": "00905860",
        "n_compared": 3, "n_ok": 2, "n_mismatch": 1, "n_unchecked": 0, "named_rows_n": 3,
        "reported_summary": got["reported_summary"], "expanded_scope": got["expanded_scope"],
        "wiki_table": got["wiki_table"], "summary_line": got["summary_line"],
    })
    assert "Requester báo: RAM, ổ cứng\nPhạm vi đối chiếu (quy trình mở rộng): nhóm RAM, Lưu trữ\nSKU: 00905860" in note["ticket_note"]
    assert "requester nêu" not in note["ticket_note"]


@pytest.mark.parametrize("bad_rule", ["rule1", "rule2", "rule3", "rule4", "rule5"])
def test_no_hardcoded_sku_category_or_property_name_in_v128_rules(bad_rule):
    """AD-30 general-rule guard: s02e_spec_compare must never special-case SKU codes, categories, or propertyNames."""
    exprs = "\n".join(d["expr"] for d in STEPS["s02e_spec_compare"]["params"]["derivations"])
    for forbidden in ("00905860", "00907960", "ssdtype", "ssdcapacity", "warrantymonth", "wattage",
                      "cardonboardmemory", "carddiscretegraphicsmemory", "do hoa", "trash"):
        assert forbidden not in exprs.lower(), (bad_rule, forbidden)
