"""#2746 SR-01.2 (2.3.3): self-hosted OCR image-vs-description verification tests."""
from __future__ import annotations

from services.tests.test_ams_2746_sr012_pack import LP, LP_INACTIVE, _derive, _s02d, _steps


def test_attachment_fetch_shrinks_large_images_for_aegis_gateway():
    params = _steps()["s00d_jira_get_attachment"]["params"]
    assert params["max_bytes"] == 300000 and params["max_px"] == 1600


def test_image_vs_description_ocr_check_covers_name_lcv_ui_truncation_and_tcqg():
    def _chk(ocr_texts, *, lcv=LP, name="Dx Test", tcqg="790000000000001"):
        ocr = [{"document": {"text": t}} for t in ocr_texts]
        return _derive("s00f_image_check", {"lcv_id": lcv, "ocr": ocr, "ticket_name": name, "ticket_tcqg": tcqg})

    # 1) Full match: name + full LCV + TCQG => ok (no mismatch)
    ok = _chk([f"Họ tên: Dx Test\nMã LCV: {LP}\nMã TCQG: 790000000000001"])
    assert (ok["has_ocr_text"], ok["lcv_ok"], ok["tcqg_ok"], ok["name_ok"], ok["image_desc_mismatch"]) == (1, 1, 1, 1, 0)

    # 2) UI-truncated LCV (prefix LP900000... or suffix ...0002) still counts as matched
    ui_prefix = _chk(["DX TEST | LP900000... | 790000000000001"])
    assert (ui_prefix["lcv_ok"], ui_prefix["image_desc_mismatch"]) == (1, 0)

    # 3) Wrong LCV on image => image_desc_mismatch
    bad_lcv = _chk([f"Dx Test - {LP_INACTIVE} - 790000000000001"])
    assert (bad_lcv["lcv_ok"], bad_lcv["image_desc_mismatch"]) == (0, 1)

    # 4) Wrong TCQG on image => image_desc_mismatch
    bad_tcqg = _chk([f"Dx Test - {LP} - 790000000000999"])
    assert (bad_tcqg["tcqg_ok"], bad_tcqg["image_desc_mismatch"]) == (0, 1)

    # 5) Wrong customer name on image => image_desc_mismatch
    bad_name = _chk([f"Nguyễn Văn Khác - {LP} - 790000000000001"])
    assert (bad_name["name_ok"], bad_name["image_desc_mismatch"]) == (0, 1)

    # 6) Empty / unreadable OCR => safe fallback (no false mismatch)
    empty = _chk([])
    assert (empty["has_ocr_text"], empty["image_desc_mismatch"]) == (0, 0)

    # 7) Exact comment text & handoff shape for image_desc_mismatch
    out = _s02d("image_desc_mismatch", reporter_name="baobtg")
    assert (out["pl"], out["pl_classify_only"], out["reply_only"], out["assignee_team"], out["epic"],
            out["start_on_conclusion"], out["issue_type_to"]) == ("Vaccine", True, True, "", "", "today", "Support Request")
    assert out["reply_text"] == "Dear [~baobtg], kiểm tra lại thông tin hình đính kèm và description đang không chính xác. Vui lòng chỉnh sửa lại"
    assert _s02d("image_desc_mismatch", reporter_name="")["reply_text"] == (
        "Dear anh/chị, kiểm tra lại thông tin hình đính kèm và description đang không chính xác. Vui lòng chỉnh sửa lại"
    )
