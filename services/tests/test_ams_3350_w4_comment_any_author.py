"""#3350 (INC-18.1, INC-02.1, INC-02.2) — mã đơn / link / SKU bổ sung ở bình luận của mọi người trừ bot.

Chủ chốt 17/12 (chuẩn #3087, khuôn #3334 / #3336): ``wf_ams_inc_18_1`` nhận mã đơn từ bình luận người;
``wf_ams_inc_02_1`` / ``wf_ams_inc_02_2`` CHỈ mở nguồn link / SKU / mã sản phẩm của cổng đầu vào —
lời báo (``s00g_claim_text`` …) vẫn chỉ đọc tiêu đề + mô tả. Bình luận bot loại theo SỔ
(``excluded_indexes``), KHÔNG theo tên tác giả (bot đăng dưới tên Monitor). Offline, no DB: đánh giá
đúng các ``derivations`` của bước cổng trong pack w4 bằng ``expr_engine``.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W4 = "ams-w4-channel-integration-check.json"
GATE = {"wf_ams_inc_18_1": "s00b_ticket_facts", "wf_ams_inc_02_1": "s00c_inputs_extract",
        "wf_ams_inc_02_2": "s00c_inputs"}
VERSION = {"wf_ams_inc_18_1": "1.6.2", "wf_ams_inc_02_1": "1.9.1", "wf_ams_inc_02_2": "1.8.1"}
CODE = "1191000000000000000001"
CODE2 = "1191000000000000000002"
LINK = "https://fptshop.com.vn/dien-thoai/iphone-15"
LINK2 = "https://fptshop.com.vn/dien-thoai/samsung-s24?sku=00812345"
ORDER_LINK = "https://fptshop.com.vn/gio-hang/chi-tiet/1191000000000000000001"
CART_LINK = "https://fptshop.com.vn/gio-hang"
BOT = "AMS đã tra: SKU 99999999 và mã " + CODE2 + " (kết quả của quy trình)."


def _pack() -> dict:
    return json.loads((PACKS / W4).read_text("utf-8"))


def _wf(wid: str, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wid)


def _step(wid: str, sid: str) -> dict:
    return next(s for s in _wf(wid)["definition"]["steps"] if s["id"] == sid)


def _gate(wid: str, wf: dict | None = None) -> dict:
    return next(s for s in (wf or _wf(wid))["definition"]["steps"] if s["id"] == GATE[wid])


def _derive(wid: str, base: dict, *, comments=None, excluded: str = "", **row) -> dict:
    """Run the gate step's derivations top to bottom over one input row (as column_derive does)."""
    col = {**base, **row, "comments": comments, "excluded_indexes": excluded}
    for d in _gate(wid)["params"]["derivations"]:
        if d["expr"] == "None":   # trailing rows only drop the raw input columns
            continue
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _c(body: str) -> dict:
    return {"body": body, "author": "Nguyễn Văn A", "author_name": "Nguyễn Văn A"}


# ---------------------------------------------------------------- INC-18.1
B18 = {"summary": "Đơn lệch trạng thái", "description": "Nhờ AMS kiểm tra giúp.\r\nCảm ơn", "error": "",
       "attachments": [], "monitor_email": "m@x", "typed_code": "", "typed_shop": ""}


def _d18(**kw) -> dict:
    return _derive("wf_ams_inc_18_1", B18, **kw)


def test_18_a_code_in_a_comment_of_another_person_is_read():
    col = _d18(comments=[_c(f"Em gửi lại mã đơn {CODE} ạ")])
    assert col["codes"] == [CODE] and col["ready"] == 1 and col["lookup"] == 1


def test_18_b_a_code_in_the_bots_own_comment_is_not_read():
    # bot đăng dưới tên Monitor ⇒ loại theo SỔ (excluded_indexes), không theo tên tác giả
    col = _d18(comments=[_c(BOT.replace("SKU 99999999", CODE))], excluded="0")
    assert col["codes"] == [] and col["ready"] == 0
    assert _d18(comments=[_c(f"mã {CODE}")], excluded="")["codes"] == [CODE]   # sổ rỗng ⇒ đọc


def test_18_c_input_then_description_win_and_conflicts_still_ask():
    assert _d18(comments=[_c(CODE2)], typed_code=CODE)["codes"] == [CODE]
    col = _d18(description=f"Đơn {CODE}", comments=[_c(f"đúng rồi {CODE}")])
    assert col["codes"] == [CODE] and col["ready"] == 1          # cùng mã ở hai nơi ⇒ một mã
    col = _d18(description=f"Đơn {CODE}", comments=[_c(f"đính chính {CODE2}")])
    assert col["codes"] == [CODE] and col["ready"] == 1          # mô tả có mã ⇒ bình luận không gộp vào
    col = _d18(description=f"Đơn {CODE} và {CODE2}")
    assert col["count"] == 2 and col["ready"] == 0               # hai mã khác nhau trong cùng nguồn ⇒ hỏi lại
    col = _d18(comments=[_c(f"mã {CODE}"), _c(f"đính chính {CODE2}")])
    assert col["codes"] == [CODE2] and col["ready"] == 1         # bình luận mới nhất có mã thắng (như INC-09.1)
    col = _d18(comments=[_c(f"mã {CODE}"), _c("cảm ơn nhé")])
    assert col["codes"] == [CODE] and col["ready"] == 1          # bình luận mới không có mã ⇒ lấy cái cũ hơn
    col = _d18(comments=[_c(f"mã {CODE} và {CODE2}")])
    assert col["count"] == 2 and col["ready"] == 0               # hai mã trong cùng một bình luận ⇒ hỏi lại


def test_18_c2_a_drive_id_in_a_comment_does_not_make_a_second_code():
    """Mô tả 1 mã + bình luận có id Drive dài (20–32 ký tự) ⇒ vẫn 1 mã, mã của mô tả (chuẩn #3334)."""
    long_id = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"[:28]
    col = _d18(description=f"Đơn {CODE}", comments=[_c(f"file https://drive.google.com/file/d/{long_id}/view")])
    assert col["ready"] == 1 and col["count"] == 1 and col["codes"] == [CODE]


def test_18_c3_the_reask_text_says_the_code_can_be_answered_by_comment():
    reply = next(d for d in _step("wf_ams_inc_18_1", "s03e_ticket_text")["params"]["derivations"] if d["as"] == "reply_action")
    assert "bình luận" in reply["expr"] and "'need_code'" in reply["expr"]


def test_18_d_a_late_comment_survives_many_long_old_ones_and_a_long_description_does_not_blank_it():
    longs = [_c(f"dòng {n} " + "z " * 3000) for n in range(4)]
    col = _d18(comments=longs + [_c(f"Mã đơn đúng: {CODE}")])
    assert col["codes"] == [CODE]
    bot = _c(f"AMS {CODE2} " + "b " * 5000)
    assert _d18(comments=[_c(f"mã {CODE}"), bot], excluded="1")["codes"] == [CODE]
    col = _d18(description="x " * 6000 + CODE2, comments=[_c(f"mã {CODE}")])
    assert col["text_too_long"] == 1 and col["codes"] == [CODE]   # mô tả dài bỏ như cũ, bình luận vẫn đọc


def test_18_e_unreadable_ticket_reads_nothing_and_the_shop_stays_main_text_only():
    assert _d18(comments=[_c(f"mã {CODE}")], error="timeout")["codes"] == []
    col = _d18(comments=[_c(f"mã {CODE}, mã shop 12345")])
    assert col["codes"] == [CODE] and col["ticket_shop"] == ""   # chỉ mở nguồn mã đơn


# ---------------------------------------------------------------- INC-02.1
B21 = {"summary": "Sản phẩm hiển thị sai", "description": "Nhờ AMS kiểm tra.", "ref": "", "promo": "",
       "log_code": "", "has_media": 1, "monitor": "m@x", "ticket_read": 1}


def _d21(**kw) -> dict:
    return _derive("wf_ams_inc_02_1", B21, **kw)


def test_21_a_product_link_or_sku_in_a_comment_of_another_person_is_read():
    col = _d21(comments=[_c(f"Link sản phẩm: {LINK}")])
    assert col["ref_text"] == LINK and col["has_product"] and col["link_kind"] == "product"
    assert col["link_slug"] == "dien-thoai/iphone-15" and col["ready"]
    col = _d21(comments=[_c("SKU: 12345678 nhé")])
    assert col["sku"] == "12345678" and col["has_product"] and col["need_lookup"]


def test_21_b_a_product_in_the_bots_own_comment_is_not_read():
    col = _d21(comments=[_c(BOT + " " + LINK)], excluded="0")
    assert col["ref_text"] == "" and not col["has_product"] and col["link_kind"] == ""
    assert _d21(comments=[_c(BOT)])["sku"] == "99999999"          # sổ rỗng ⇒ mọi bình luận đều đọc


def test_21_c_input_and_description_win_over_comments():
    assert _d21(ref="11112222", comments=[_c(LINK)])["sku"] == "11112222"
    col = _d21(ref=ORDER_LINK, comments=[_c(LINK)])               # ô nhập là link đơn ⇒ không lấy link của người khác
    assert col["ref_text"] == "" and col["link_kind"] == "order"
    col = _d21(description="SKU 11112222", comments=[_c(f"SKU 33334444 {LINK}")])
    assert col["sku"] == "11112222" and col["link_kind"] == "" and col["product_urls"] == []
    col = _d21(description=f"Xem {LINK2}", comments=[_c(LINK)])
    assert col["ref_text"] == LINK2 and col["product_urls"] == [LINK2]


def test_21_d_a_comment_link_never_flips_link_kind_wrongly():
    # link đơn / link giỏ hàng của người khác ở bình luận KHÔNG được thành link_kind order/non_product
    col = _d21(comments=[_c(f"Đơn đây {ORDER_LINK} và {CART_LINK}")])
    assert col["link_kind"] == "" and col["order_urls"] == [] and not col["has_product"]
    # mô tả có link đơn, bình luận có link sản phẩm ⇒ nhận sản phẩm, link đơn của mô tả giữ nguyên
    col = _d21(description=f"Đơn {ORDER_LINK}", comments=[_c(f"Sản phẩm {LINK}")])
    assert col["order_urls"] == [ORDER_LINK] and col["ref_text"] == LINK and col["link_kind"] == "product"
    # mô tả chỉ có link đơn, bình luận không có gì ⇒ như cũ
    col = _d21(description=f"Đơn {ORDER_LINK}", comments=[_c("ok")])
    assert col["link_kind"] == "order" and not col["has_product"]


def test_21_e_promo_and_order_codes_stay_main_text_only():
    col = _d21(comments=[_c(f"KM-ABC123 và đơn {CODE}")])
    assert col["promotion_code"] == "" and col["order_code_extracted"] == "" and not col["ready"]


def test_21_f_long_texts_do_not_blank_each_other():
    col = _d21(description="x " * 6000, comments=[_c("SKU 12345678")])
    assert col["text_too_long"] and col["sku"] == "12345678"
    longs = [_c(f"dòng {n} " + "z " * 3000) for n in range(4)]
    col = _d21(comments=longs + [_c("SKU 12345678")])
    assert col["sku"] == "12345678"
    assert _d21(comments=[_c("SKU 12345678")], ticket_read=0)["sku"] == ""


# ---------------------------------------------------------------- INC-02.2
B22 = {"summary": "Thông số sản phẩm hiển thị sai", "description": "Thiếu thông số trên app.", "ref": "",
       "has_media": 1, "monitor": "m@x", "ticket_read": 1, "display_conclusion_on": True}


def _d22(**kw) -> dict:
    return _derive("wf_ams_inc_02_2", B22, **kw)


def test_22_a_link_sku_or_upc_in_a_comment_of_another_person_is_read():
    col = _d22(comments=[_c(f"Link: {LINK2}")])
    assert col["sku"] == "00812345" and col["link_slug"] == "dien-thoai/samsung-s24" and col["ready"]
    col = _d22(comments=[_c("SKU: 12345678")])
    assert col["sku"] == "12345678" and col["has_ref"]
    col = _d22(comments=[_c("UPC: 123456789012")])
    assert col["upc"] == "123456789012" and col["has_ref"]


def test_22_b_a_product_in_the_bots_own_comment_is_not_read():
    col = _d22(comments=[_c(BOT + " " + LINK2)], excluded="0")
    assert col["sku"] == "" and col["link_slug"] == "" and not col["has_ref"] and not col["ready"]
    assert _d22(comments=[_c(BOT)])["sku"] == "99999999"          # sổ rỗng ⇒ đọc


def test_22_c_input_and_description_win_over_comments():
    assert _d22(ref="11112222", comments=[_c(LINK2)])["sku"] == "11112222"
    col = _d22(description="Thiếu thông số SKU 11112222", comments=[_c(f"SKU 33334444 {LINK2}")])
    assert col["sku"] == "11112222" and col["link_slug"] == ""
    col = _d22(description="Thiếu thông số UPC 123456789012", comments=[_c(LINK2)])
    assert col["upc"] == "123456789012" and col["sku"] == ""      # mô tả có UPC ⇒ bình luận không giành chỗ
    col = _d22(description=f"Thiếu thông số {LINK}", comments=[_c(LINK2)])
    assert col["link_slug"] == "dien-thoai/iphone-15"


def test_22_d_the_claim_side_of_the_gate_ignores_comments():
    quiet = _d22(comments=None)
    noisy = _d22(comments=[_c("sai thông số, lỗi hiển thị trên web, bị trống " + LINK2)])
    for key in ("has_bug", "has_spec_or_bug", "channel", "channel_text", "text_no_link", "has_blank_word"):
        assert noisy[key] == quiet[key], key
    assert quiet["channel"] == "app" and noisy["channel"] == "app"
    # mô tả không nói lỗi, bình luận nói lỗi ⇒ vẫn chưa sẵn sàng (lời báo chỉ từ mô tả)
    col = _d22(summary="Nhờ kiểm tra", description="Nhờ AMS kiểm tra giúp", comments=[_c("thiếu thông số, sai " + LINK2)])
    assert not col["has_spec_or_bug"] and not col["ready"] and col["sku"] == "00812345"


def test_22_e_long_texts_do_not_blank_each_other():
    col = _d22(description="x " * 6000, comments=[_c("SKU: 12345678")])
    assert col["text_too_long"] and col["sku"] == "12345678"
    longs = [_c(f"dòng {n} " + "z " * 3000) for n in range(4)]
    col = _d22(comments=longs + [_c("SKU: 12345678")])
    assert col["sku"] == "12345678"


# ---------------------------------------------------------------- structure
def test_the_bot_comment_block_is_wired_before_each_gate():
    for wid in GATE:
        wf = _wf(wid)
        ids = [s["id"] for s in wf["definition"]["steps"]]
        assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index(GATE[wid]), wid
        row = _gate(wid, wf)["inputs"]["rows"][0]
        assert row["comments"] == "${s00a_jira_get_issue.comments?}", wid
        assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}", wid
        assert "ib_comment_history" in _gate(wid, wf)["depends_on"], wid


def test_the_claim_steps_of_02_x_do_not_read_comments():
    # lời báo: chỉ tiêu đề + mô tả (chủ chốt 17/12) — không bước nào của chuỗi claim nhận bình luận
    for wid, steps in (("wf_ams_inc_02_1", ("s00g_claim_text", "s00h_claim_extract", "s00i_claims")),
                       ("wf_ams_inc_02_2", ("s00g_claim_text", "s00h_claim_extract", "s00i_claims"))):
        by = {s["id"]: s for s in _wf(wid)["definition"]["steps"]}
        for sid in steps:
            assert "comment" not in json.dumps(by[sid]), (wid, sid)
    for wid in ("wf_ams_inc_02_1", "wf_ams_inc_02_2"):   # chỉ bước cổng đọc ib_comment_history
        users = [s["id"] for s in _wf(wid)["definition"]["steps"]
                 if "ib_comment_history" in json.dumps(s) and s["id"] not in ("ib_comment_history",)]
        assert users == [GATE[wid]], (wid, users)


def test_overlay_and_pack_agree_and_other_workflows_keep_their_version():
    ovl = json.loads((PACKS / "authoring" / W4).read_text("utf-8"))["workflows"]
    pack = _pack()
    for wid in GATE:
        assert _wf(wid, pack)["version"] == ovl[wid]["version"] == VERSION[wid], wid
        assert {"block": "ams_agent_comments", "before": GATE[wid]} in ovl[wid]["include_blocks"], wid
        assert ovl[wid]["steps"][GATE[wid]]["params"] == _gate(wid)["params"], wid
        assert ovl[wid]["steps"][GATE[wid]]["inputs"] == _gate(wid)["inputs"], wid
    for wid in ("wf_ams_inc_09_1", "wf_ams_inc_02_3", "wf_ams_inc_04_1", "wf_ams_inc_04_2"):
        assert not any(s["id"] == "ib_agent_comments" and wid in GATE for s in _wf(wid)["definition"]["steps"])


def test_no_derivation_name_is_defined_twice():
    # the engine refuses ("duplicate derivation output name") — only input columns may be reset to None
    for wid in GATE:
        step = _gate(wid)
        names = [d["as"] for d in step["params"]["derivations"]]
        inputs = set(step["inputs"]["rows"][0])
        dups = {n for n in names if names.count(n) > 1}
        assert dups <= inputs, (wid, dups - inputs)


def test_21_g_the_newest_comment_wins_when_several_carry_a_reference():
    col = _d21(comments=[_c("SKU 00811111"), _c("Em đính chính: SKU 00822222")])
    assert col["sku"] == "00822222"
    col = _d21(comments=[_c("SKU 00811111"), _c("cảm ơn nhé")])
    assert col["sku"] == "00811111"                               # bình luận mới không có tham chiếu ⇒ lấy cái cũ hơn


def test_22_f_the_newest_comment_wins_when_several_carry_a_reference():
    col = _d22(comments=[_c("SKU 00811111"), _c("Em đính chính: SKU 00822222")])
    assert col["sku"] == "00822222"
    col = _d22(comments=[_c("UPC ABC123456"), _c("UPC XYZ987654")])
    assert col["upc"] == "XYZ987654"
