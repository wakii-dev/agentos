"""#3400 SR-02.2 VAC (AMS 18/12, VADS-10297): Epic ở Bước 5 và bảng điều kiện CTKM đầy đủ.

Gốc (đọc DB CI, run_091a9878491f4b8a / VADS-35893):
* 1 ``ams_w2_conclusions`` 1.67.0: mọi hàng SR-02.2-VAC có ``epic`` rỗng ⇒ ``s03e_handoff`` truyền epic rỗng cho W1-02.
* 2 ``s01b_order_list`` bỏ ``lines[]`` (itemCode dịch vụ + ``attachments[].itemCode`` = SKU vắc-xin), ``total``, ``orderChanel``,
  ``orderType`` ⇒ hàng «Sản phẩm áp dụng (chỉ hiện)» ghi đơn «—», không có hàng tổng giá trị / kênh / đầu ra, loại trừ chỉ «Lưu ý».
* 3 CTKM thật KM-1226-0033 «00049351 và (00038241 hoặc 00038220)» có ``itemInputReplaces[]`` mà bảng không đọc.

Mỗi hành vi có mutant riêng: gỡ đúng một chỗ sửa ⇒ ca thật (chạy workflow trên fake engine với mock đơn / CTKM) đỏ.
Dữ liệu = fixture mock (KM-1226-0033 là câu trả lời thật, đã bỏ tên người; đơn …041 / …042 tổng hợp). Offline, không DB.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.tools.mcp_client_hub import McpCallError, _validate
from services.tests.test_ams_2087_sr022_vac_pack import ROOT, W2, _load, _mutant, _table, _wf
from services.tests.test_ams_3351_sr022_vac_type_comment import ORDER_A, _desc, run_ticket

EPIC = "VADS-10297"
VAC = "SR-02.2-VAC"
STEP_ROWS = {"applied_ok", "applied_config_differs", "not_on_order_reason", "not_on_order_unknown", "no_promo_on_order"}
ASK_ROWS = {"order_not_found", "promotion_not_found"}
ORDER_AND_OR, ORDER_NO_OR = "58002999990000000000041", "58002999990000000000042"
PROMO_VAC_OVERLAY = ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json"
PROMO_FIXTURE = ROOT / "tools/mcp_mock/fixtures/vac-promotion-read.json"
GRID = "s02d_grid_rows"


def grid(so, km, pack=None):
    run = run_ticket("Kiểm tra khuyến mãi", _desc(so, km), pack=pack, key="VADS-35893", order=so)
    out = run["outputs"][GRID]["rows_derived"]
    rows = out["records"][0]["grid_all"] if isinstance(out, dict) else out[0]["grid_all"]
    return run, rows


def pick(rows, code, item):
    found = [r for r in rows if r["code"] == code and r["item"] == item]
    assert len(found) == 1, (code, item, [(r["code"], r["item"]) for r in rows])
    return found[0]


def handoff_epic(run):
    return ((run["outputs"].get("s03e_handoff") or {}).get("inputs") or {}).get("epic")


# ------------------------------------------------------------------------------------------------ A. Epic
def test_epic_is_on_every_step5_row_and_absent_on_requester_rows_in_pack_and_overlay():
    for pack, table in ((_load(W2), _table(_load(W2), "ams_w2_conclusions")),
                        (None, next(t for t in _load(PROMO_VAC_OVERLAY)["pack"]["tables"] if t["name"] == "ams_w2_conclusions"))):
        rows = {r["conclusion"]: r for r in table["rows"] if r["use_case"] == VAC and r["project"] == "VADS"}
        assert set(rows) == STEP_ROWS | ASK_ROWS
        assert {c: r["epic"] for c, r in rows.items() if c in STEP_ROWS} == {c: EPIC for c in STEP_ROWS}
        assert {c: r["epic"] for c, r in rows.items() if c in ASK_ROWS} == {c: "" for c in ASK_ROWS}
        assert all(rows[c]["in_masterdata"] is True for c in STEP_ROWS) and all(rows[c]["in_masterdata"] is False for c in ASK_ROWS)
        assert table["version"] == "1.68.0"


def test_a_step5_run_hands_off_with_the_epic_and_a_requester_row_run_does_not():
    run, _ = grid(ORDER_A, "KM-1226-0034")          # CTKM không có trên đơn ⇒ Bước 5 (not_on_order_*)
    assert handoff_epic(run) == EPIC
    run, _ = grid(ORDER_A, "KM-1126-9999")          # CTKM không tồn tại ⇒ nhờ Requester sửa phiếu (Bước 8)
    assert handoff_epic(run) in ("", None)


def test_mutant_epic_back_to_empty_is_red():
    pack = _load(W2)
    for r in _table(pack, "ams_w2_conclusions")["rows"]:
        if r["use_case"] == VAC:
            r["epic"] = ""
    run, _ = grid(ORDER_A, "KM-1226-0034", pack=pack)
    assert handoff_epic(run) in ("", None)           # the pack of the old 1.67.0 hands off without epic


# ------------------------------------------------------------------------------------------------ B/C. SKU
def test_replace_sku_makes_the_or_line_pass_and_the_attachment_skus_are_shown():
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033")
    a, b = (pick(rows, "KM-1226-0033", f"Sản phẩm áp dụng (dòng {n})") for n in (1, 2))
    assert (a["config"], a["order"], a["result"]) == ("00049351", "00049351", "Đạt")
    assert (b["config"], b["order"], b["result"]) == ("00038241 hoặc 00038220", "00038220", "Đạt")


def test_a_missing_and_line_is_not_met_and_the_order_skus_are_listed():
    _, rows = grid(ORDER_NO_OR, "KM-1226-0033")
    a, b = (pick(rows, "KM-1226-0033", f"Sản phẩm áp dụng (dòng {n})") for n in (1, 2))
    assert a["result"] == "Đạt"
    assert (b["order"], b["result"]) == ("00040035, 00049351", "Không đạt")      # dịch vụ + SKU kèm theo (attachments)


def test_a_category_line_is_never_silent_it_is_unchecked():
    _, rows = grid(ORDER_A, "KM-1126-0029")                                           # CTKM nhóm hàng 34, không có bản đồ nhóm → SKU
    r = pick(rows, "KM-1126-0029", "Sản phẩm áp dụng")
    assert (r["config"], r["order"], r["result"]) == ("nhóm 34", "00040035", "Chưa đối chiếu")


def test_mutant_replace_skus_ignored_is_red():
    pack = _mutant("s02b_promo_facts", "line_cands", " + [r for r in (map_value('itemInputReplaces', t) or []) if r]", "")
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033", pack=pack)
    assert pick(rows, "KM-1226-0033", "Sản phẩm áp dụng (dòng 2)")["result"] != "Đạt"


def test_mutant_order_attachments_dropped_is_red():
    pack = _mutant("s01b_order_facts", "sku_all", " + [map_value('itemCode', a, None) for a in (map_value('attachments', l, None) or []) if a]", "")
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033", pack=pack)
    assert pick(rows, "KM-1226-0033", "Sản phẩm áp dụng (dòng 1)")["result"] != "Đạt"


# ------------------------------------------------------------------------------------------------ D. other rows
def test_amount_condition_is_shown_with_both_totals_and_never_decided():
    # chưa có bằng chứng upstream so với total hay totalBill (AMS 18/12) ⇒ chỉ hiện, luôn «Chưa đối chiếu»
    _, rows = grid(ORDER_A, "KM-1226-0034 KM-1226-0035")
    low = pick(rows, "KM-1226-0034", "Tổng giá trị đơn")
    ok = pick(rows, "KM-1226-0035", "Tổng giá trị đơn")
    assert (low["config"], low["order"], low["result"]) == ("loại TotalOrderAmount: từ 500000 đ", "total 380000 đ; totalBill 280000 đ", "Chưa đối chiếu")
    assert (ok["config"], ok["result"]) == ("loại TotalOrderAmount: từ 300000 đ đến 400000 đ", "Chưa đối chiếu")


def test_mutant_amount_decided_again_is_red():
    pack = _mutant("s02b_promo_facts", "grid_amt", "'result': 'Chưa đối chiếu'}]", "'result': ('Không đạt' if col['amt_min'][i] > num(col['order_total']) else 'Đạt')}]")
    _, rows = grid(ORDER_A, "KM-1226-0034", pack=pack)
    assert pick(rows, "KM-1226-0034", "Tổng giá trị đơn")["result"] != "Chưa đối chiếu"       # the mutant decides ⇒ the real test above is red


def test_channel_row_shows_raw_codes_both_sides_and_stays_unchecked():
    _, rows = grid(ORDER_A, "KM-1126-0029")
    r = pick(rows, "KM-1126-0029", "Kênh áp dụng")
    assert (r["config"], r["order"], r["result"]) == ("kênh không khai báo; loại đơn không khai báo", "kênh 14; loại đơn 8", "Chưa đối chiếu")


def test_output_condition_row_is_display_only_with_the_items():
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033")
    r = pick(rows, "KM-1226-0033", "Điều kiện đầu ra (chỉ hiện)")
    assert (r["config"], r["result"]) == ("GetItemCode 00030868 x1", "Chưa đối chiếu")


def test_mutant_no_output_row_is_red():
    pack = _mutant("s02b_promo_facts", "blocks", " + col['grid_out'][i]", "")
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033", pack=pack)
    assert not [r for r in rows if r["item"].startswith("Điều kiện đầu ra")]


def test_exclusion_is_not_met_when_one_promotion_lists_the_other_and_both_are_on_the_order_or_asked():
    _, rows = grid(ORDER_A, "KM-1126-0029 KM-1126-0108")   # 0029 đang áp trên đơn, 0108 được hỏi và loại trừ 0029
    a = pick(rows, "KM-1126-0108", "CTKM loại trừ")
    b = pick(rows, "KM-1126-0029", "CTKM loại trừ")       # chiều ngược: 0029 không khai loại trừ nhưng 0108 loại trừ nó
    assert (a["config"], a["order"], a["result"]) == ("KM-1126-0029", "xung đột: KM-1126-0029", "Không đạt")
    assert (b["config"], b["order"], b["result"]) == ("không khai báo", "xung đột: KM-1126-0108", "Không đạt")


def test_exclusion_passes_when_the_other_promotion_is_neither_on_the_order_nor_asked():
    _, rows = grid("58002999990000000000012", "KM-1126-0108")  # đơn …012 chỉ áp KM-1126-0103; 0029 không có trên đơn, không được hỏi
    r = pick(rows, "KM-1126-0108", "CTKM loại trừ")
    assert (r["order"], r["result"]) == ("KM-1126-0103", "Đạt")


def test_mutant_exclusion_never_hit_is_red():
    pack = _mutant("s02b_promo_facts", "excl_hits", "p != col['codes'][i] and (", "p != col['codes'][i] and 1 == 0 and (")
    _, rows = grid(ORDER_A, "KM-1126-0029 KM-1126-0108", pack=pack)
    assert not [r for r in rows if r["item"] == "CTKM loại trừ" and r["result"] == "Không đạt"]


# ------------------------------------------------------------------------------------------------ schema, old and new aegis select
def _payload(with_replaces):
    tool = json.loads(PROMO_FIXTURE.read_text("utf-8"))["tools"][0]
    answer = copy.deepcopy(tool["fixture_overrides"]["KM-1226-0033"])
    if not with_replaces:
        for it in answer["itemInputs"]:
            it.pop("itemInputReplaces")
        for o in answer["outputs"]:
            o.pop("outputReplaces")
    return tool["output_schema"], answer


@pytest.mark.parametrize("with_replaces", [True, False])
def test_the_promotion_contract_accepts_the_answer_with_and_without_replaces(with_replaces):
    schema, answer = _payload(with_replaces)
    _validate(answer, schema, what="Kết quả trả về")
    assert ("itemInputReplaces" in answer["itemInputs"][1]) is with_replaces
    assert (answer["itemInputs"][1].get("itemInputReplaces") or [{}])[0].get("itemCode") == ("00038220" if with_replaces else None)


def test_mutant_contract_without_the_replace_keys_rejects_the_new_answer():
    schema, answer = _payload(True)
    schema = copy.deepcopy(schema)
    del schema["properties"]["itemInputs"]["items"]["properties"]["itemInputReplaces"]
    del schema["properties"]["outputs"]["items"]["properties"]["outputReplaces"]
    with pytest.raises(McpCallError):
        _validate(answer, schema, what="Kết quả trả về")


def test_the_answer_before_aegis_582_runs_green_and_reads_the_listed_sku_only():
    _, rows = grid(ORDER_AND_OR, "KM-1226-0036")           # cùng CTKM, khóa itemInputReplaces / outputReplaces vắng
    b = pick(rows, "KM-1226-0036", "Sản phẩm áp dụng (dòng 2)")
    assert (b["config"], b["result"]) == ("00038241", "Không đạt")      # chưa có SKU «hoặc» ⇒ chỉ đọc 00038241, không lỗi
    assert pick(rows, "KM-1226-0036", "Điều kiện đầu ra (chỉ hiện)")["config"] == "GetItemCode 00030868 x1"


# ------------------------------------------------------------------------------------------------ review 18/12
def test_exclusion_is_unchecked_not_passed_when_a_peer_config_was_not_read():
    # KM-1126-0107 trả mã KHÁC (đọc không hợp lệ) ⇒ không biết nó có loại trừ 0108 không: không được «Đạt» im lặng
    _, rows = grid("58002999990000000000012", "KM-1126-0108 KM-1126-0107")
    r = pick(rows, "KM-1126-0108", "CTKM loại trừ")
    assert r["result"] == "Chưa đối chiếu" and "KM-1126-0107" in r["order"] and "chưa đọc được cấu hình" in r["order"]


def test_mutant_exclusion_passes_with_an_unread_peer_is_red():
    pack = _mutant("s02b_promo_facts", "grid_excl", "'Đạt' if len(col['excl_unverified'][i]) == 0 else 'Chưa đối chiếu'", "'Đạt'")
    _, rows = grid("58002999990000000000012", "KM-1126-0108 KM-1126-0107", pack=pack)
    assert pick(rows, "KM-1126-0108", "CTKM loại trừ")["result"] == "Đạt"


def test_gift_lines_are_not_order_skus():
    _, rows = grid(ORDER_NO_OR, "KM-1226-0033")          # đơn …042 có dòng quà 00038241 (isPromotion Y)
    b = pick(rows, "KM-1226-0033", "Sản phẩm áp dụng (dòng 2)")
    assert (b["order"], b["result"]) == ("00040035, 00049351", "Không đạt")


def test_mutant_gift_lines_counted_is_red():
    pack = _mutant("s01b_order_facts", "sku_all", " and cell_text(map_value('isPromotion', l, None)) in ['N', '']", "")
    _, rows = grid(ORDER_NO_OR, "KM-1226-0033", pack=pack)
    assert pick(rows, "KM-1226-0033", "Sản phẩm áp dụng (dòng 2)")["result"] == "Đạt"


def test_fixture_exclusion_has_the_real_shape_code_is_the_excluded_promotion():
    tool = json.loads(PROMO_FIXTURE.read_text("utf-8"))["tools"][0]["fixture_overrides"]["KM-1126-0108"]
    e = tool["promotionExcludes"][0]
    assert (e["code"], e["promotionCode"]) == ("KM-1126-0029", "KM-1126-0108")


# ------------------------------------------------------------------------------------------------ #3401 (E2E VADS-35903)
def test_exclusion_row_is_always_present_even_when_nothing_is_declared():
    # KM-1226-0033 không khai loại trừ và không CTKM nào khác ⇒ trước đây KHÔNG có hàng, AMS tưởng chưa kiểm
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033")
    r = pick(rows, "KM-1226-0033", "CTKM loại trừ")
    assert (r["config"], r["order"], r["result"]) == ("không khai báo", "—", "—")


def test_exclusion_row_with_declared_nothing_passes_against_a_read_peer():
    _, rows = grid(ORDER_A, "KM-1226-0034")       # đơn …914 đang áp KM-1126-0029 (đã đọc, không loại trừ 0034)
    r = pick(rows, "KM-1226-0034", "CTKM loại trừ")
    assert (r["config"], r["order"], r["result"]) == ("không khai báo", "KM-1126-0029", "Đạt")


def test_mutant_exclusion_row_only_when_declared_is_red():
    pack = _mutant("s02b_promo_facts", "grid_excl", " for i in range(len(col['codes'] or []))]", " if len(col['excl_codes'][i]) > 0 or len(col['excl_hits'][i]) > 0 else [] for i in range(len(col['codes'] or []))]")
    _, rows = grid(ORDER_AND_OR, "KM-1226-0033", pack=pack)
    assert not [r for r in rows if r["item"] == "CTKM loại trừ"]
