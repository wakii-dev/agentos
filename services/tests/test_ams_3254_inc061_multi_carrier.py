"""TADS-69029 (chị Ngân, 2026-12-16): INC-06.1 ticket NHIỀU ĐƠN KHÁC HÃNG.

#3073 (TADS-68687) chỉ tính tới ticket 1 đơn 1 hãng: `ticket_carrier` giữ ĐÚNG MỘT hãng, lấy
phần tử đầu theo thứ tự bảng `carrier_pairs`. Ticket có Xanh SM + Ahamove bị chốt là Ahamove,
nên 2 ảnh cổng Xanh SM thành «sai hãng» ⇒ comment đòi gửi lại, trong khi requester đã gửi đủ
4 ảnh.

Nay `ticket_carriers` là DANH SÁCH hãng (khử trùng) và `nvc_bad` chỉ gắn cờ khi hãng đọc được
từ ảnh KHÔNG nằm trong danh sách. Thêm `carrier_miss` + dòng `image_carrier_all`: hãng có trong
ticket mà chưa có ảnh cổng thì hỏi lại.

FAIL-SAFE giữ tinh thần #3073 — chỉ kiểm phủ khi `can_enforce=1`, đọc được hãng của MỌI ảnh nvc
(`nvc_unknown=0`) và ticket có >= 2 hãng. Ticket 1 hãng giữ nguyên hành vi cũ.

KHÔNG đụng ngưỡng số ảnh: logic đó ở skill `ams_ticket_required_check` dùng chung W1/W2/W5/W6.
"""
import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACK = Path("services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
AUTH = Path("services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")


def _pack():
    return json.loads(PACK.read_text("utf-8"))


def _wf(d):
    return next(w for w in d["workflows"] if w.get("id") == "wf_ams_w1_01")


def _steps(d):
    return {s["id"]: s for s in _wf(d)["definition"]["steps"]}


def _table(d, name="ams_required_fields"):
    return next(t for t in d["tables"] if t["name"] == name)


def _rows(d, use_case="INC-06.1"):
    return [r for r in _table(d)["rows"] if r["use_case"] == use_case]


# ── OCR thật của TADS-69029 (chụp lại từ s03i_req_classify, run_4bc2e2eeb0704638) ──────
RSA_TXT = ("trang chu / don hang / lich su don hang / chi tiet don hang\n"
           "< 6606344 | hoan tat | giao hang: | da xac nhan | tra he | y van don\n"
           "dang xu ly\n02/12/2026 08:58\nten san pham\ntragutan f.t 24v - keo ngam\n"
           "trang thai giao hang x\nthong tin ma van don\n"
           "ma van don | nha van chuyen | thoi gian dat hang\n"
           "52f065s | xanh sm | 02/12/2026 08:56\nthoi gian du kien giao hang")
RSA_TXT_2 = ("trang chu / lich su don hang / chi tiet don hang\n"
             "0616525\ndang xu ly (da day don)\ngiao hang: nvc huy\nmua lai\n"
             "ghi chu cua khach\nnote don hang\ndat hang thanh cong\n"
             "ten san pham\ngazgo 200mg mega 3x10")
NVC_XANH = ("# trang thai van don tai nvc — xanh sm\n"
            "| **ma don hang** | 80006729301796176606344 |\n| **nvc** | xanhsm |\n"
            "| **ma van don (nvc)** | 01m8t7jbp2ajm6f3m0q52f065s |\n"
            "| **trang thai tai nvc** | **da giao (completed)** |\n"
            "**moc thoi gian tai nvc**\n| tao don | 02/12/2026 08:57 |")
NVC_AHA = ("# trang thai van don tai nvc — ahamove\n"
           "| ma don hang | 80006130321795590616525 |\n| **nvc** | ahamove |\n"
           "| **ma van don (nvc)** | 26weyxnx |\n"
           "| **trang thai tai nvc** | **dang giao (in process)** |\n"
           "**moc thoi gian tai nvc**\n| tao don | 25/11/2026 14:16 |")
# Cùng khuôn ảnh cổng, hãng khác hẳn (không có trong ticket).
NVC_GHN = ("# trang thai van don tai nvc — ghn\n"
           "| ma don hang | 80006130321795590616525 |\n| **nvc** | ghn |\n"
           "| **ma van don (nvc)** | 26weyxnx |\n"
           "| **trang thai tai nvc** | **dang giao** |\n**moc thoi gian tai nvc**")
# Ảnh cổng đọc được nhưng KHÔNG ra tên hãng (OCR mờ ô NVC).
NVC_NO_CARRIER = ("# trang thai van don tai nvc\n"
                  "| ma don hang | 80006130321795590616525 |\n"
                  "| **ma van don (nvc)** | 26weyxnx |\n"
                  "| **trang thai tai nvc** | **dang giao** |\n**moc thoi gian tai nvc**")

# Ticket thật TADS-69029: 2 đơn, 2 hãng.
SUM_2 = "[AI TEST] Lệch trạng thái giao hàng đơn hàng ↔ nhà vận chuyển (Xanh SM)"
DESC_2 = ("Trang thai giao hang tren RSA khac nha van chuyen, nho kiem tra don sau:\n"
          " - 80006729301796176606344 (Xanh SM)\n"
          " - 80006130321795590616525 (Ahamove)")
# Ticket 1 hãng (hành vi #3073 phải giữ nguyên).
SUM_1 = "Lệch trạng thái giao hàng (Ahamove)"
DESC_1 = "80006130321795590616525 (Ahamove)"


def _doc(text):
    return {"document": {"text": text}}


def _img(n):
    return [{"filename": f"img{i}.png"} for i in range(n)]


def _classify(images, ocr, n_inline=0, summary="", description=""):
    cls = _steps(_pack())["s03i_req_classify"]
    col = {"images": images, "ocr": ocr, "n_inline": n_inline,
           "summary": summary, "description": description}
    for de in cls["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


# ── ca của chị Ngân: 2 đơn khác hãng, ảnh đủ và đúng ────────────────────────
def test_tads_69029_two_carriers_with_matching_images_is_not_flagged():
    """TADS-69029: 2 ảnh RSA + 2 ảnh cổng đúng 2 hãng ⇒ không «sai hãng», không «thiếu hãng».
    Trước #3254 ca này cho carrier_ok_flag='' nên máy đòi gửi lại ảnh."""
    c = _classify(_img(4), [_doc(RSA_TXT), _doc(NVC_XANH), _doc(RSA_TXT_2), _doc(NVC_AHA)],
                  summary=SUM_2, description=DESC_2)
    assert sorted(c["ticket_carriers"]) == ["ahamove", "xanh sm"]
    assert sorted(c["img_carriers"]) == ["ahamove", "xanh sm"]
    assert c["nvc_bad"] == [] and c["carrier_mismatch"] == 0
    assert c["carrier_ok_flag"] == "1"
    assert c["carrier_miss"] == [] and c["carrier_all_flag"] == "1"


def test_ticket_carriers_deduplicated():
    """«xanh sm» có 3 alias trong carrier_pairs — danh sách hãng phải khử trùng."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_XANH)],
                  summary="Xanh SM / XanhSM / GSM", description="80006729301796176606344 (Xanh SM)")
    assert c["ticket_carriers"] == ["xanh sm"]


# ── không hồi quy #3073: ticket 1 hãng, ảnh cổng sai hãng ───────────────────
def test_single_carrier_mismatch_still_flagged():
    """Hành vi #3073 giữ nguyên: đơn Ahamove mà ảnh cổng là Xanh SM ⇒ carrier_ok_flag=''."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_XANH)], summary=SUM_1, description=DESC_1)
    assert c["ticket_carriers"] == ["ahamove"]
    assert c["nvc_bad"] == ["xanh sm"] and c["carrier_mismatch"] == 1
    assert c["carrier_ok_flag"] == "" and c["mismatch_carrier"] == "xanh sm"


def test_single_carrier_match_still_passes():
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_AHA)], summary=SUM_1, description=DESC_1)
    assert c["carrier_ok_flag"] == "1" and c["carrier_all_flag"] == "1"


def test_foreign_carrier_image_flagged_even_with_two_ticket_carriers():
    """Ticket Xanh SM + Ahamove mà có thêm ảnh cổng GHN ⇒ vẫn báo «không khớp hãng»."""
    c = _classify(_img(4), [_doc(RSA_TXT), _doc(NVC_XANH), _doc(NVC_AHA), _doc(NVC_GHN)],
                  summary=SUM_2, description=DESC_2)
    assert c["nvc_bad"] == ["ghn"] and c["carrier_ok_flag"] == ""


# ── carrier_miss: thiếu ảnh cổng của một hãng ───────────────────────────────
def test_missing_carrier_image_is_reported():
    """2 đơn khác hãng, gửi đủ 2 ảnh RSA nhưng chỉ 1 ảnh cổng Xanh SM
    ⇒ carrier_all_flag='' (hỏi xin nốt ảnh cổng Ahamove)."""
    c = _classify(_img(3), [_doc(RSA_TXT), _doc(NVC_XANH), _doc(RSA_TXT_2)],
                  summary=SUM_2, description=DESC_2)
    assert c["carrier_ok_flag"] == "1"          # ảnh gửi không sai hãng
    assert c["carrier_miss"] == ["ahamove"] and c["miss_carrier"] == "ahamove"
    assert c["carrier_all_flag"] == ""


def test_missing_carrier_failsafe_when_an_image_carrier_unreadable():
    """FAIL-SAFE: một ảnh cổng không đọc được hãng ⇒ KHÔNG kết luận thiếu (tránh đòi ảnh đã có)."""
    c = _classify(_img(3), [_doc(RSA_TXT), _doc(NVC_XANH), _doc(NVC_NO_CARRIER)],
                  summary=SUM_2, description=DESC_2)
    assert c["nvc_unknown"] >= 1
    assert c["carrier_miss"] == [] and c["carrier_all_flag"] == "1"


def test_missing_carrier_failsafe_single_carrier_ticket():
    """Ticket 1 hãng không bao giờ bị kiểm phủ — giữ nguyên luồng cũ."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(RSA_TXT_2)], summary=SUM_1, description=DESC_1)
    assert c["ticket_carriers"] == ["ahamove"]
    assert c["carrier_miss"] == [] and c["carrier_all_flag"] == "1"


def test_missing_carrier_failsafe_when_more_carriers_than_orders():
    """Ticket 1 ĐƠN mà mô tả nhắc tên hãng thứ hai (vd «đơn Xanh SM nhưng trên portal Ahamove
    không thấy») ⇒ ticket_carriers có 2 hãng nhưng chỉ 1 ảnh RSA. KHÔNG được đòi ảnh cổng
    Ahamove vì đơn đó không tồn tại."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_XANH)],
                  summary="Lệch trạng thái giao hàng (Xanh SM)",
                  description="80006729301796176606344 (Xanh SM) — tra tren portal Ahamove khong thay don")
    assert sorted(c["ticket_carriers"]) == ["ahamove", "xanh sm"]
    assert c["rsa_count"] == 1
    assert c["carrier_miss"] == [] and c["carrier_all_flag"] == "1"


def test_missing_carrier_failsafe_when_cannot_classify():
    """can_enforce=0 (có ảnh không phân loại được) ⇒ không kiểm phủ."""
    c = _classify(_img(3), [_doc(RSA_TXT), _doc(NVC_XANH), _doc("mo khong ro")],
                  summary=SUM_2, description=DESC_2)
    assert c["can_enforce"] == 0
    assert c["carrier_miss"] == [] and c["carrier_all_flag"] == "1"


# ── bảng + nối dây ──────────────────────────────────────────────────────────
def test_image_carrier_all_row_exists_with_ngan_wording():
    d = _pack()
    row = next(r for r in _rows(d) if r["field"] == "image_carrier_all")
    assert row["ask"] == ("thiếu ảnh trạng thái trên portal của một nhà vận chuyển trong ticket — "
                          "ticket có nhiều đơn khác hãng, nhờ anh/chị gửi đủ ảnh portal cho từng hãng")
    assert row["image_row"] == "1" and row["source"] == "" and row["pattern"] == ""


def test_image_carrier_all_wired_into_required_check():
    prov = _steps(_pack())["s03r_required"]["inputs"]["rows"][0]["provided"]
    # #3261b: hai cờ này đi qua s03o_order_pick (carrier_*_eff) thay vì thẳng từ s03i
    assert prov["image_carrier_all"] == "${s03o_order_pick.rows_derived.0.carrier_all_eff || ''}"
    assert prov["image_carrier"] == "${s03o_order_pick.rows_derived.0.carrier_ok_eff || ''}"


def test_image_threshold_untouched():
    """#3254 KHÔNG đụng ngưỡng số ảnh (skill dùng chung W1/W2/W5/W6)."""
    assert _steps(_pack())["s03r_required"]["skill_ref"]["version"] == "1.7.0"  # #3259: = 1.6.0 for image rows
    img = next(r for r in _rows(_pack()) if r["field"] == "image")
    assert img["pattern"] == "" and img["source"] == ""


def test_versions_pinned():
    d = _pack()
    auth = json.loads(AUTH.read_text("utf-8"))
    assert _wf(d)["version"] == auth["workflows"]["wf_ams_w1_01"]["version"] == "1.168.0"
    assert _table(d)["version"] == "1.61.0"
