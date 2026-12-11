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
NVC_TXT = ("Thong tin ma van don Xanh SM Nha van chuyen Da tao van don Da huy van don "
           "Thoi gian dat hang Thong tin dat hang")


def _classify(images, ocr, n_inline):
    cls = _steps(_pack())["s03i_req_classify"]
    col = {"images": images, "ocr": ocr, "n_inline": n_inline}
    for de in cls["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


def _doc(text):
    return {"document": {"text": text}}


def _img(n):
    return [{"filename": f"img{i}.png"} for i in range(n)]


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


def test_inline_pasted_image_counts_in_fallback():
    """1 ảnh attach + 1 ảnh dán inline ⇒ fallback đếm ≥2."""
    assert _classify(_img(1), [_doc(RSA_TXT)], 1)["image_ok_flag"] == "1"


# ── cấu trúc pack ────────────────────────────────────────────────────────────
def test_inc061_image_row_moved_to_workflow_logic():
    row = next(r for r in _table(_pack())["rows"]
               if r.get("use_case") == "INC-06.1" and r.get("field") == "image")
    # logic phân loại chuyển sang workflow ⇒ không còn đếm image_attachment ở skill
    assert row["source"] == "" and row["pattern"] == ""


def test_required_fields_table_version_bumped():
    assert _table(_pack())["version"] == "1.37.0"  # #3018: + max_values / ask_over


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
    assert _wf(_pack())["version"] == "1.125.1"
