"""SR-22.2 — ảnh kết quả theo góp ý chị Ngân (TADS-69131 ý 3, TADS-69096).

Ba chỗ chị nêu, cộng một chỗ tự rà:

* «Điều kiện đầu vào» hỏi TIỀN mà cột «Đơn thực tế» trả lời bằng mã SKU ⇒ ngưỡng tiền của
  CTKM chưa bao giờ được kiểm. Giờ điều kiện ``qualifierCode == 'TotalOrder'`` tách thành
  dòng riêng «Tổng tiền đơn hàng», so với ``total`` của đơn (và ``totalBill``); hai mốc cho
  kết quả khác nhau ⇒ «không đối chiếu», không đoán.
* «Kênh áp dụng» ghi cứng «đơn không có dữ liệu kênh». API danh sách CTKM KHÔNG trả
  ``channelName`` (kiểm response thật 18/12/2026) nên nhánh «mọi kênh» không bao giờ chạy
  được: cả ba CTKM của TADS-69096 đều để kênh «Tất cả» mà máy in ra GUID rồi bỏ trống.
* «Chương trình KM loại trừ» sinh cả cặp đơn↔đơn. Chị chỉ muốn cặp CTKM-trên-đơn ↔
  CTKM-requester-hỏi.
* (tự rà) mã không tồn tại trên Promotion kéo theo luôn câu «không được áp trên đơn» ⇒ một
  ticket ra hai hướng xử lý ngược nhau.

Dữ liệu lấy từ lượt chạy thật của TADS-69096 (đơn 80006293511794816299577: total 4.950.000,
totalBill 4.925.000, orderChanel "2").

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
AUTHORING = PACKS / "authoring/fragments/wf_ams_sr_22_2.json"
ALL_CHANNELS = "edb93796-cfaa-42c9-972d-a10ff19431ac"
OFFLINE = "f2913e83-5495-469a-957a-c0b97e8e2a2d"
RSA_ECOM = "37ba6ac0-f38b-468f-aae9-e4b254287fbc"
TOTAL, BILL = 4950000, 4925000


def _pack() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == "wf_ams_sr_22_2")


def _step(wf: dict, sid: str) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


def _exprs(wf: dict, sid: str) -> dict:
    return {d["as"]: d["expr"] for d in _step(wf, sid)["params"]["derivations"]}


def _table(name: str, pack: dict | None = None) -> dict:
    return next(t for t in (pack or _pack())["tables"] if t["name"] == name)


def _money_cond(op: str, value: str) -> dict:
    names = {"GreaterThanOrEqual": "Lớn hơn hoặc bằng", "LessThanOrEqual": "Nhỏ hơn hoặc bằng"}
    return {"value": value, "quantity": 0, "groupCode": "0", "operatorCode": op,
            "operatorName": names.get(op, op), "qualifierCode": "TotalOrder",
            "qualifierName": "Tổng đơn hàng"}


def _promo(code: str, *, conds: list | None = None, channel: str = ALL_CHANNELS,
           found: int = 1, failed: int = 0, excl: str = "", i: int = 0) -> dict:
    return {"i": i, "code": code, "found": found, "failed": failed, "dup": 0, "total": 1,
            "name": code, "cond_ok": 1 if conds is not None else 0, "skus": ["00503293"],
            "p": {"code": code, "channelIds": channel, "promotionExclude": excl},
            "cd": {"input": {"include": [{"key": "0", "value": conds or []}], "exclude": []},
                   "output": {"include": [], "exclude": []}}}


def _rows(wf: dict, name: str, promos: list, **col_extra) -> list:
    col = {"promos": promos, "order_total": TOTAL, "order_total_bill": BILL,
           "order_channel": "2", "channel_names": _table("ams_lc_promotion_channels")["rows"],
           "channel_map": _table("ams_lc_order_channel_map")["rows"],
           "order_codes_all": [], "asked_rows": [], "line_rows": [], "applied_rows": []}
    col.update(col_extra)
    return evaluate(_exprs(wf, "s02d_promo_conditions")[name], {"col": col})


# ── chị Ngân ý 3a: điều kiện tiền ────────────────────────────────────────────────
def test_the_money_threshold_of_a_promotion_is_finally_compared_with_the_order_total():
    """Đỏ khi quay lại: trước đây ngưỡng tiền KHÔNG được kiểm một lần nào."""
    wf = _wf()
    rows = _rows(wf, "rows_money", [_promo("KM-1226-3216", conds=[
        _money_cond("GreaterThanOrEqual", "1600001"), _money_cond("LessThanOrEqual", "1800000")])])
    assert len(rows) == 1
    assert rows[0]["condition"] == "Tổng tiền đơn hàng"
    assert rows[0]["required"] == "Tổng đơn hàng Lớn hơn hoặc bằng 1600001, Tổng đơn hàng Nhỏ hơn hoặc bằng 1800000"
    assert rows[0]["actual"] == "tổng đơn hàng 4950000 đ (sau giảm 4925000 đ)"
    assert rows[0]["status"] == "không đạt"   # 4.950.000 ngoài [1.600.001 … 1.800.000]


def test_the_two_promotions_that_really_applied_on_the_order_pass_the_money_row():
    wf = _wf()
    for code, lo, hi in (("KM-1026-057", "2000000", "40000000"), ("KM-0126-038", "1000000", None)):
        conds = [_money_cond("GreaterThanOrEqual", lo)]
        if hi:
            conds.append(_money_cond("LessThanOrEqual", hi))
        assert _rows(wf, "rows_money", [_promo(code, conds=conds)])[0]["status"] == "đạt"


def test_a_promotion_without_a_money_condition_makes_no_money_row():
    wf = _wf()
    assert _rows(wf, "rows_money", [_promo("KM-X", conds=[])]) == []


def test_an_order_without_a_total_is_not_compared_instead_of_guessed():
    wf = _wf()
    row = _rows(wf, "rows_money", [_promo("KM-X", conds=[_money_cond("GreaterThanOrEqual", "1")])],
                order_total=None)[0]
    assert row["status"] == "không đối chiếu"
    assert row["actual"] == "đơn không có tổng tiền để đối chiếu"


def test_when_before_and_after_discount_disagree_the_row_says_so_rather_than_picking_one():
    """4.950.000 đạt mà 4.925.000 không đạt ⇒ không khẳng định."""
    wf = _wf()
    row = _rows(wf, "rows_money", [_promo("KM-X", conds=[_money_cond("GreaterThanOrEqual", "4930000")])])[0]
    assert row["status"] == "không đối chiếu"


def test_an_operator_the_workflow_does_not_know_is_never_turned_into_a_verdict():
    wf = _wf()
    cond = _money_cond("GreaterThanOrEqual", "1") | {"operatorCode": "BetweenSomething"}
    assert _rows(wf, "rows_money", [_promo("KM-X", conds=[cond])])[0]["status"] == "không đối chiếu"


def test_the_input_row_no_longer_answers_a_money_question_with_a_sku():
    """Ô «CTKM yêu cầu» của «Điều kiện đầu vào» không còn nhắc điều kiện tiền."""
    wf = _wf()
    rows = _rows(wf, "rows_sku", [_promo("KM-1226-3216", conds=[
        _money_cond("GreaterThanOrEqual", "1600001")])])
    assert "Tổng đơn hàng" not in rows[0]["required"]
    assert rows[0]["required"] == "mọi sản phẩm"


def test_the_money_row_is_part_of_the_evidence_table():
    wf = _wf()
    assert "col['rows_money']" in _exprs(wf, "s02d_promo_conditions")["cond_rows"]


# ── chị Ngân ý 3c: kênh bán hàng ────────────────────────────────────────────────
def test_a_promotion_open_to_every_channel_is_read_as_such_not_printed_as_a_guid():
    """Cả ba CTKM của TADS-69096 để «Tất cả»; máy từng in GUID rồi bỏ trống."""
    wf = _wf()
    row = _rows(wf, "rows_other", [_promo("KM-1226-3216", channel=ALL_CHANNELS)])[0]
    assert row["required"] == "mọi kênh (CTKM không giới hạn kênh)"
    assert row["actual"] == "đơn thuộc kênh nào cũng được"
    assert row["status"] == "đạt"
    assert ALL_CHANNELS not in row["required"]


def test_a_channel_restricted_promotion_is_compared_with_the_sales_channel_of_the_order():
    wf = _wf()
    hit = _rows(wf, "rows_other", [_promo("KM-X", channel=OFFLINE)])[0]
    assert hit["required"] == "kênh Offline"
    assert hit["actual"] == "đơn bán qua MobileRSA — kênh Offline"
    assert hit["status"] == "đạt"
    miss = _rows(wf, "rows_other", [_promo("KM-X", channel=RSA_ECOM)])[0]
    assert miss["required"] == "kênh RSA Ecom"
    assert miss["status"] == "không đạt"


def test_a_sales_channel_that_is_not_in_the_map_is_not_compared_rather_than_guessed():
    wf = _wf()
    row = _rows(wf, "rows_other", [_promo("KM-X", channel=OFFLINE)], order_channel="5")[0]
    assert row["status"] == "không đối chiếu"
    assert row["actual"] == "đơn bán qua kênh 5 (chưa có trong bảng quy đổi kênh)"


def test_an_order_without_a_channel_is_not_compared():
    wf = _wf()
    row = _rows(wf, "rows_other", [_promo("KM-X", channel=OFFLINE)], order_channel=None)[0]
    assert row["status"] == "không đối chiếu"
    assert row["actual"] == "đơn không có dữ liệu kênh để đối chiếu"


def test_a_channel_id_outside_the_table_still_shows_the_raw_id_and_no_verdict():
    wf = _wf()
    row = _rows(wf, "rows_other", [_promo("KM-X", channel="00000000-dead-beef-0000-000000000000")])[0]
    assert row["required"] == "kênh mã 00000000-dead-beef-0000-000000000000"
    assert row["status"] == "không đối chiếu"


def test_a_promotion_listing_several_channels_matches_on_any_of_them():
    wf = _wf()
    row = _rows(wf, "rows_other", [_promo("KM-X", channel=f"{RSA_ECOM},{OFFLINE}")])[0]
    assert row["status"] == "đạt"


# ── chị Ngân ý 3b: CTKM loại trừ ────────────────────────────────────────────────
def _excl_rows(wf, promos, order_codes, asked):
    return _rows(wf, "rows_excl", promos, order_codes_all=order_codes,
                 asked_rows=[{"code": c, "state": "on_order"} for c in asked])


def test_exclusion_is_only_checked_between_the_asked_code_and_the_codes_on_the_order():
    """Dòng 16 và 25 của ảnh chị Ngân là cặp đơn↔đơn: phải biến mất."""
    wf = _wf()
    promos = [_promo("KM-1226-3216", i=0), _promo("KM-1026-057", i=1), _promo("KM-0126-038", i=2)]
    rows = _excl_rows(wf, promos, ["KM-1026-057", "KM-0126-038"], ["KM-1226-3216"])
    asked_row = next(r for r in rows if r["code"] == "KM-1226-3216")
    assert "KM-1026-057" in asked_row["actual"] and "KM-0126-038" in asked_row["actual"]
    for code in ("KM-1026-057", "KM-0126-038"):
        other = next(r for r in rows if r["code"] == code)
        assert "KM-1026-057" not in other["actual"] or code == "KM-1026-057"
        assert other["actual"].count("KM-") <= 1, other["actual"]


def test_a_code_on_the_order_is_still_checked_against_the_asked_code_both_ways():
    wf = _wf()
    promos = [_promo("KM-ASK", i=0), _promo("KM-ON", i=1, excl="KM-ASK")]
    rows = _excl_rows(wf, promos, ["KM-ON"], ["KM-ASK"])
    assert next(r for r in rows if r["code"] == "KM-ON")["status"] == "không đạt"
    assert next(r for r in rows if r["code"] == "KM-ASK")["status"] == "không đạt"


# ── tự rà: một kết luận ra hai lệnh ngược nhau ──────────────────────────────────
def _known(wf, asked_rows, promos):
    col = {"asked_rows": asked_rows, "promos": promos}
    return evaluate(_exprs(wf, "s02d_promo_conditions")["asked_missing_known_count"], {"col": col})


def test_a_code_that_does_not_exist_on_promotion_no_longer_also_says_not_applied():
    """TADS-69096: «nhờ Requester sửa Description» NỐI «chuyển PL kiểm» — hai hướng ngược nhau."""
    wf = _wf()
    asked = [{"code": "KM-0126-03828374", "state": "missing_final"}]
    unknown = [_promo("KM-0126-03828374", found=0)]
    assert _known(wf, asked, unknown) == 0

    rule = next(r for r in _step(wf, "s03a_detect")["params"]["rules"] if r["id"] == "mismatch_found")
    assert [c["column"] for c in rule["conditions"]] == ["order_found", "complete", "asked_missing_known_found"]


def test_a_code_that_exists_but_was_not_applied_is_still_reported_as_before():
    wf = _wf()
    asked = [{"code": "KM-REAL", "state": "missing_final"}]
    assert _known(wf, asked, [_promo("KM-REAL", found=1)]) == 1


def test_a_promotion_the_workflow_could_not_read_does_not_fall_through_without_a_conclusion():
    """Đọc Promotion lỗi ⇒ vẫn phải có kết luận, không để hở."""
    wf = _wf()
    asked = [{"code": "KM-ERR", "state": "missing_final"}]
    assert _known(wf, asked, [_promo("KM-ERR", found=0, failed=1)]) == 1


def test_a_code_still_on_the_order_never_counts_as_missing():
    wf = _wf()
    assert _known(wf, [{"code": "KM-ON", "state": "on_order"}], [_promo("KM-ON")]) == 0


# ── bảng ────────────────────────────────────────────────────────────────────────
def test_the_promotion_channel_table_is_the_list_the_service_returns():
    rows = _table("ams_lc_promotion_channels")["rows"]
    assert len(rows) == 8
    assert {r["channel_id"]: r["channel_name"] for r in rows}[ALL_CHANNELS] == "Tất cả"
    assert [r["channel_name"] for r in rows if r["channel_code"] == "2"] == ["Offline"]


def test_only_the_confirmed_sales_channel_is_mapped_the_rest_stay_uncompared():
    rows = _table("ams_lc_order_channel_map")["rows"]
    assert rows == [{"order_channel": "2", "order_channel_name": "MobileRSA", "promotion_channel": "Offline"}]


def test_the_authoring_fragment_and_the_finished_pack_agree():
    frag = json.loads(AUTHORING.read_text("utf-8"))
    assert frag["workflow"]["version"] == _wf()["version"] == "1.9.1"
    assert frag["workflow"]["definition"]["steps"] == _wf()["definition"]["steps"]
    for name in ("ams_lc_promotion_channels", "ams_lc_order_channel_map"):
        assert name in frag["external_tables"]
