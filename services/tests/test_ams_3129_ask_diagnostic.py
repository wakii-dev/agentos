"""#3129 (TADS-68795/68802) — bổ sung ảnh xong mà vẫn thiếu thì phải NÓI RÕ, không im lặng.

Bối cảnh: bộ quét chạy mỗi 3 phút nên có luật chống comment trùng
(`s04e_comment_text.dup_comment`, dùng ở guard `s06b_jira_add_comment`):
nội dung trùng KHÍT comment đã có thì không đăng. Trước #3129 câu hỏi lần 2
giống hệt lần 1 nên requester bổ sung ảnh xong không nhận được phản hồi nào.

Cách sửa: câu hỏi mang theo chẩn đoán theo TRẠNG THÁI ticket (đã đọc mấy ảnh,
thiếu loại ảnh nào). Ticket đổi ⇒ chuỗi đổi ⇒ qua được chống trùng.
Ticket không đổi ⇒ chuỗi không đổi ⇒ vẫn bị chặn ⇒ KHÔNG spam.
"""
import json
import pathlib

from services.runtime.specs.expr_engine import evaluate

PACK = pathlib.Path("services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")


def _pack():
    return json.loads(PACK.read_text(encoding="utf-8"))


def _step(sid):
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


def _ask(use_case="INC-06.1", img_n=0, img_rsa=0, img_nvc=0, asks=("thiếu ảnh",)):
    """Chạy các derivation của s03b_ask_reasons với đầu vào tối thiểu."""
    st = _step("s03b_ask_reasons")
    col = {
        "rules": [], "present": {}, "reasons": [], "missing_hit": 1, "mention": "",
        "key": "TADS-68795", "route_note": "", "styles": [], "use_case": use_case,
        "reporter_name": "chiennd22", "unlisted_note": "", "order_mismatch": 0,
        "summary_order_codes": [], "desc_order_codes": [], "summary": "", "description": "",
        "over_cap": [], "image_link_only": 0, "image_link_ask": "",
        "img_n": img_n, "img_rsa": img_rsa, "img_nvc": img_nvc,
    }
    for de in st["params"]["derivations"]:
        if de["as"] == "unique_asks":          # bỏ qua bảng rules, nạp thẳng câu hỏi
            col["unique_asks"] = list(asks)
            continue
        if de["as"] == "asks":
            col["asks"] = list(asks)
            continue
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


def test_inputs_wired_to_classifier():
    row = _step("s03b_ask_reasons")["inputs"]["rows"][0]
    assert row["img_n"] == "${s03i_req_classify.rows_derived.0.n_attach || 0}"
    assert row["img_rsa"] == "${s03i_req_classify.rows_derived.0.rsa_count || 0}"
    assert row["img_nvc"] == "${s03i_req_classify.rows_derived.0.nvc_count || 0}"


def test_no_image_yet_keeps_the_original_wording():
    """Lần hỏi đầu (chưa có ảnh nào) phải giữ nguyên câu cũ."""
    col = _ask(img_n=0)
    assert col["image_diag"] == ""
    assert col["ask_text"] == "thiếu ảnh"


def test_supplemented_but_rsa_missing_says_so():
    """Đúng ca TADS-68802: có 3 ảnh nhưng không nhận ra ảnh RSA."""
    col = _ask(img_n=3, img_rsa=0, img_nvc=3)
    assert "em đã đọc 3 ảnh đính kèm" in col["image_diag"]
    assert "trạng thái đơn trên RSA" in col["image_diag"]
    assert "portal nhà vận chuyển" not in col["image_diag"]
    assert col["ask_text"] != "thiếu ảnh"          # ⇒ qua được luật chống trùng


def test_supplemented_but_carrier_missing_says_so():
    col = _ask(img_n=2, img_rsa=2, img_nvc=0)
    assert "portal nhà vận chuyển" in col["image_diag"]
    assert "trạng thái đơn trên RSA" not in col["image_diag"]


def test_both_kinds_missing_lists_both():
    col = _ask(img_n=2, img_rsa=0, img_nvc=0)
    assert "trạng thái đơn trên RSA" in col["image_diag"]
    assert "portal nhà vận chuyển" in col["image_diag"]


def test_enough_images_adds_nothing():
    """Đủ 2 loại ảnh ⇒ không chẩn đoán gì (ticket đi tiếp, hoặc thiếu field khác)."""
    assert _ask(img_n=2, img_rsa=1, img_nvc=1)["image_diag"] == ""


def test_other_use_cases_untouched():
    assert _ask(use_case="INC-14.1", img_n=3, img_rsa=0, img_nvc=0)["image_diag"] == ""
    assert _ask(use_case="SR-14.1", img_n=2)["ask_text"] == "thiếu ảnh"


def test_same_ticket_state_gives_same_text_so_dedup_still_blocks():
    """Chống spam: ticket không đổi ⇒ chuỗi y hệt ⇒ luật chống trùng vẫn chặn."""
    a = _ask(img_n=3, img_rsa=0, img_nvc=3)["ask_text"]
    b = _ask(img_n=3, img_rsa=0, img_nvc=3)["ask_text"]
    assert a == b


def test_more_images_changes_the_text_so_the_reply_gets_through():
    """Bổ sung thêm ảnh ⇒ chuỗi đổi ⇒ comment mới được đăng."""
    before = _ask(img_n=2, img_rsa=0, img_nvc=2)["ask_text"]
    after = _ask(img_n=3, img_rsa=0, img_nvc=3)["ask_text"]
    assert before != after


def test_w1_01_version_bumped():
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert wf["version"] == "1.171.0"
