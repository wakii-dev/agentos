"""TADS-68600 (chị Ngân, 2026-12-10): INC-06.1 phải phân biệt LOẠI ảnh — đủ 1 ảnh trạng thái
trên RSA + 1 ảnh portal nhà vận chuyển. Hai ảnh cùng loại (vd 2 ảnh RSA) ⇒ VẪN thiếu, không
đẩy dự án. OCR text + từ khoá trong wf_ams_w1_01 (s03i_req_classify) → provided.image.

Khoá: dòng ams_required_fields INC-06.1 image đổi source '' + pattern '' (logic ở workflow);
4 bước OCR+phân loại; present của skill không đổi. Fallback đếm ≥2 khi OCR không đọc được / có
ảnh dán inline, để không chặn ticket hợp lệ."""
import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACK = Path("services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")


def _pack():
    return json.loads(PACK.read_text("utf-8"))


def _wf(d):
    return next(w for w in d["workflows"] if w.get("id") == "wf_ams_w1_01")


def _steps(d):
    return {s["id"]: s for s in _wf(d)["definition"]["steps"]}


def _table(d):
    def walk(o):
        if isinstance(o, dict):
            if o.get("name") == "ams_required_fields" and "rows" in o:
                return o
            for v in o.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(o, list):
            for v in o:
                r = walk(v)
                if r:
                    return r
        return None
    return walk(d)


# ── logic phân loại ──────────────────────────────────────────────────────────
RSA_TXT = ("Trang thai don hang Hoan tat Kenh ban hang Web ban hang RSA NV tao 00017 "
           "Loai don hang Diem F-Sell Tien ban dau")
# Chữ thật trên cổng hãng vận chuyển (ảnh chị Ngân gửi ở TADS-68795/68802).
# TRƯỚC #3128 fixture này chép nhầm chữ của popup «Trạng thái giao hàng» TRÊN RSA.
NVC_TXT = ("Trang thai van don tai NVC Xanh SM Ma don hang 80006130321795590616525 "
           "NVC XANH SM Ma van don (NVC) 26WEYXNX Trang thai tai NVC Dang giao "
           "Moc thoi gian tai NVC Tao don Lay hang")


def _classify(images, ocr, n_inline, summary="", description=""):
    cls = _steps(_pack())["s03i_req_classify"]
    col = {"images": images, "ocr": ocr, "n_inline": n_inline,
           "summary": summary, "description": description}
    for de in cls["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


def _doc(text):
    return {"document": {"text": text}}


def _img(n):
    return [{"filename": f"img{i}.png"} for i in range(n)]


def _source(attachments):
    src = _steps(_pack())["s03i_req_image_source"]
    col = {"attachments": attachments, "summary": "", "description": "", "comments": []}
    for de in src["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


# ── TADS-68703 (chị Ngân, 2026-12-11): ảnh bị bỏ sót vì attachment Jira không có mime_type ──
def test_attachments_without_mime_type_are_recognized_by_extension():
    """Dữ liệu Jira thật (jira_get_issue) chỉ trả id/filename/url, KHÔNG có mime_type.
    Trước đây bộ lọc bắt buộc mime_type khớp image/* ⇒ rớt hết ⇒ ticket đủ ảnh vẫn báo «thiếu ảnh»
    (TADS-68690/68696/68703, kẹt cả phiếu duyệt lẫn hỏi đáp). Nay nhận ảnh theo đuôi file."""
    atts = [{"id": "1", "filename": "screenshot-1.png", "url": "u"},
            {"id": "2", "filename": "trang-thai-van-don-nvc.png", "url": "u"}]
    assert _source(atts)["image_count"] == 2


def test_mime_type_still_recognized_when_present():
    assert _source([{"id": "1", "filename": "a.png", "mime_type": "image/png"}])["image_count"] == 1


def test_non_image_extension_excluded():
    atts = [{"id": "1", "filename": "report.pdf"}, {"id": "2", "filename": "a.jpeg"}]
    assert _source(atts)["image_count"] == 1


def test_run_screenshot_still_excluded_by_filename():
    assert _source([{"id": "1", "filename": "board-run_0123456789abcdef.png"}])["image_count"] == 0


def test_oversize_image_still_excluded_when_size_known():
    atts = [{"id": "1", "filename": "big.png", "size": 4000000}]
    assert _source(atts)["image_count"] == 0


# ── TADS-68687 (chị Ngân, 2026-12-11): ảnh cổng NVC sai hãng → «ảnh không khớp» ───────────
NVC_AHA = ("Thong tin ma van don Ahamove Nha van chuyen Da tao van don Da huy van don "
           "Thoi gian dat hang Thong tin dat hang")
NVC_NO_CARRIER = ("Trang thai van don tai NVC Ma don hang 80006130321795590616525 "
                  "Ma van don (NVC) 26WEYXNX Trang thai tai NVC Dang giao Moc thoi gian tai NVC")


def test_carrier_mismatch_is_flagged_and_blocks_via_image_carrier():
    """Ticket Ahamove nhưng ảnh cổng là Xanh SM ⇒ carrier_ok_flag='' (trường image_carrier chặn),
    trong khi image_ok_flag vẫn '1' (đủ 1 RSA + 1 NVC) — đúng ý chị Ngân: báo «không khớp», không «thiếu ảnh»."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_TXT)], 0,
                  summary="Lệch trạng thái giao hàng (Ahamove)", description="80006130321795590616525 (Ahamove)")
    assert c["ticket_carrier"] == "ahamove"
    assert c["nvc_bad"] == ["xanh sm"]
    assert c["carrier_mismatch"] == 1 and c["carrier_ok_flag"] == ""
    assert c["image_ok_flag"] == "1"


def test_carrier_match_passes():
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_AHA)], 0, summary="(Ahamove)")
    assert c["carrier_mismatch"] == 0 and c["carrier_ok_flag"] == "1"


def test_unknown_ticket_carrier_is_failsafe():
    """Không nhận ra hãng của đơn ⇒ không bao giờ báo không khớp (tránh chặn nhầm)."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_TXT)], 0, summary="Lệch trạng thái giao hàng")
    assert c["ticket_carrier"] == "" and c["carrier_ok_flag"] == "1"


def test_unreadable_image_carrier_is_failsafe():
    """Ảnh cổng NVC không đọc được tên hãng ⇒ không báo không khớp."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_NO_CARRIER)], 0, summary="(Ahamove)")
    assert c["carrier_ok_flag"] == "1"


def test_image_carrier_required_row_and_wiring():
    t = _table(_pack())
    row = next(r for r in t["rows"] if r["use_case"] == "INC-06.1" and r["field"] == "image_carrier")
    assert "không khớp" in row["ask"] and row["source"] == "" and row["pattern"] == ""
    prov = _steps(_pack())["s03r_required"]["inputs"]["rows"][0]["provided"]
    # #3261b: đi qua s03o_order_pick — mã đơn thay từ bình luận thì bỏ qua kiểm hãng
    assert prov["image_carrier"] == "${s03o_order_pick.rows_derived.0.carrier_ok_eff || ''}"


def test_w1_01_version_bumped_for_carrier():
    assert next(w["version"] for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01") == "1.160.0"


def test_two_rsa_images_still_block():
    """Đúng ca chị Ngân báo: thêm ảnh RSA thứ 2 ⇒ vẫn thiếu ảnh NVC ⇒ không qua cổng."""
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(RSA_TXT)], 0)
    assert c["labels"] == ["rsa", "rsa"]
    assert c["rsa_count"] == 2 and c["nvc_count"] == 0
    assert c["image_ok_flag"] == ""


def test_two_nvc_images_still_block():
    c = _classify(_img(2), [_doc(NVC_TXT), _doc(NVC_TXT)], 0)
    assert c["labels"] == ["nvc", "nvc"]
    assert c["image_ok_flag"] == ""


def test_one_rsa_one_nvc_passes():
    c = _classify(_img(2), [_doc(RSA_TXT), _doc(NVC_TXT)], 0)
    assert sorted(c["labels"]) == ["nvc", "rsa"]
    assert c["image_ok_flag"] == "1"


def test_one_image_only_blocks():
    assert _classify(_img(1), [_doc(RSA_TXT)], 0)["image_ok_flag"] == ""


def test_zero_images_blocks():
    assert _classify([], [], 0)["image_ok_flag"] == ""


def test_ocr_unreadable_falls_back_to_count():
    """OCR không đọc được 2 ảnh ⇒ fallback đếm ≥2 (không chặn cứng)."""
    assert _classify(_img(2), [_doc(""), _doc("")], 0)["image_ok_flag"] == "1"


def test_inline_pasted_image_does_not_count_in_fallback():
    """#3100 (owner 2026-12-11, #3101): ảnh dán dạng link không đọc được ⇒ không tính.
    1 ảnh attach + 1 ảnh dán inline ⇒ vẫn thiếu (chỉ 1 ảnh đọc được)."""
    assert _classify(_img(1), [_doc(RSA_TXT)], 1)["image_ok_flag"] == ""


# ── cấu trúc pack ────────────────────────────────────────────────────────────
def test_inc061_image_row_moved_to_workflow_logic():
    row = next(r for r in _table(_pack())["rows"]
               if r.get("use_case") == "INC-06.1" and r.get("field") == "image")
    # logic phân loại chuyển sang workflow ⇒ không còn đếm image_attachment ở skill
    assert row["source"] == "" and row["pattern"] == ""


def test_required_fields_table_version_bumped():
    assert _table(_pack())["version"] == "1.59.0"  # pin theo bảng thật trên ci; #3128; #3096: SR-23.1 goal pattern + own asks; #3018: + max_values/ask_over; #3012: SR-16.1 rows; #3073: INC-06.1 image_carrier row


def test_ocr_steps_present_and_wired():
    st = _steps(_pack())
    for sid in ["s03i_req_image_source", "s03i_req_image_fetch",
                "s03i_req_image_ocr", "s03i_req_classify"]:
        assert sid in st, sid
        assert "INC-06.1" in st[sid]["guard"]
    s03r = st["s03r_required"]
    assert s03r["inputs"]["rows"][0]["provided"]["image"] == \
        "${s03i_req_classify.rows_derived.0.image_ok_flag || ''}"
    assert "s03i_req_classify" in s03r["depends_on"]
    assert _wf(_pack())["version"] == "1.160.0"


# --- #3128 (TADS-68795, TADS-68802) ---------------------------------------
# Popup «Trạng thái giao hàng» TRÊN RSA: nội dung toàn chữ vận đơn, nhưng vẫn là
# ảnh RSA. Trước #3128 nó bị gán 'nvc' ⇒ rsa_count=0 ⇒ báo «thiếu ảnh» giả.
RSA_DELIVERY_POPUP = (
    "Trang thai giao hang Thong tin ma van don Ma van don 6WEYXNX Nha van chuyen AHAMOVE "
    "Thoi gian dat hang 25/11/2026 14:10 Thoi gian du kien giao hang Thoi gian doi tac hen giao "
    "Thong tin dat hang Nguoi nhan Testing Ghi chu cua khach Dia chi nhan hang Ten san pham GAZGO "
    "Dat hang thanh cong Dang xu ly Da huy van don AHAMOVE NVC da nhan van don Da tao van don"
)


def test_3131_rsa_delivery_popup_is_rsa_not_nvc():
    """Popup «Trạng thái giao hàng» của RSA phải nhận là ảnh RSA."""
    c = _classify(_img(1), [_doc(RSA_DELIVERY_POPUP)], 0)
    assert c["labels"] == ["rsa"]


def test_3131_real_ticket_pair_passes_gate():
    """Đúng bộ ảnh TADS-68795: popup RSA + bảng cổng NVC ⇒ qua cổng ảnh."""
    c = _classify(_img(2), [_doc(RSA_DELIVERY_POPUP), _doc(NVC_TXT)], 0)
    assert sorted(c["labels"]) == ["nvc", "rsa"]
    assert c["rsa_count"] == 1 and c["nvc_count"] == 1
    assert c["image_ok_flag"] == "1"


def test_3131_two_rsa_popups_still_block():
    """Nới nhận diện nhưng KHÔNG được nới cổng: 2 ảnh RSA vẫn phải chặn."""
    c = _classify(_img(2), [_doc(RSA_DELIVERY_POPUP), _doc(RSA_DELIVERY_POPUP)], 0)
    assert c["labels"] == ["rsa", "rsa"] and c["image_ok_flag"] == ""


def test_3131_popup_rsa_plus_wrong_carrier_still_mismatch():
    """Ảnh cổng sai hãng vẫn phải báo không khớp (giữ nguyên #3073)."""
    c = _classify(_img(2), [_doc(RSA_DELIVERY_POPUP), _doc(NVC_TXT)], 0,
                  summary="Lech trang thai giao hang (Ahamove)")
    assert c["ticket_carrier"] == "ahamove"
    assert c["carrier_mismatch"] == 1 and c["carrier_ok_flag"] == ""
