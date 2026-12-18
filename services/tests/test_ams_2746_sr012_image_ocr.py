"""#2746 SR-01.2 (2.3.3): self-hosted OCR image-vs-description verification tests."""
from __future__ import annotations

from services.tests.test_ams_2746_sr012_pack import LP, LP_INACTIVE, MONITOR, _derive, _facts, _s02d, _steps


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
    assert (out["pl"], out["pl_classify_only"], out["reply_only"], out["awaiting_requester"], out["assignee_team"], out["epic"],
            out["issue_type_to"]) == ("", False, True, True, "", "", "Support Request")
    assert "start_on_conclusion" not in out  # #3343
    assert out["reply_text"] == "Kiểm tra thông tin hình đính kèm và description đang không khớp chung khách hàng, nhờ [~baobtg] kiểm tra lại"
    assert _s02d("image_desc_mismatch", reporter_name="")["reply_text"] == (
        "Kiểm tra thông tin hình đính kèm và description đang không khớp chung khách hàng, nhờ anh/chị kiểm tra lại"
    )


def test_multi_lcv_vads_35727_title_desc_check_and_verdict_aggregation():
    lp1, lp2 = LP, LP_INACTIVE
    summary = f"[AI-TEST] Hỗ trợ inactive profile khách hàng {lp2}, {lp1}"
    desc = (
        f"||*Shop*|58005|\n"
        f"||*Mô tả*|Dx Tcqg Data Lc - {lp1} - 701411420180755\n"
        f"Dx Tcqg Data Lc Vnvc - {lp2} - 701130320240072\n"
        f"KH yêu cầu xóa thông tin tài khoản của KH khỏi LONGCHAU|\n"
        f"||*Người báo*|baobtg|"
    )
    # 1) Matching multi-LCV set in Title & Description (regardless of order) => ready, extracts per-LCV specs
    g = _facts(summary + "\n" + desc, summary=summary, description=desc)
    assert (g["title_desc_mismatch"], g["cc_ok"], g["ready"], g["pre_stop"]) == (0, 1, 1, "")
    assert g["customer_specs"] == [
        {"lcv_id": lp1, "monitor_email": MONITOR, "name": "Dx Tcqg Data Lc", "tcqg": "701411420180755"},
        {"lcv_id": lp2, "monitor_email": MONITOR, "name": "Dx Tcqg Data Lc Vnvc", "tcqg": "701130320240072"},
    ]

    # 2) Title missing one of the two LCVs in Description => immediate title_desc_mismatch, 0 lookups
    bad_sum = f"[AI-TEST] Hỗ trợ inactive profile khách hàng {lp1}"
    g_mis = _facts(bad_sum + "\n" + desc, summary=bad_sum, description=desc)
    assert (g_mis["title_desc_mismatch"], g_mis["pre_stop"], g_mis["ready"], g_mis["lookup"]) == (
        1, "title_desc_mismatch", 0, [])

    # 3) s00q_phone_resolved builds 2-item lcv_lookup and 2-item name_lookup
    q = _derive("s00q_phone_resolved", {
        "cc": g["cc"], "cc_list": g["cc_list_valid"], "customer_specs": g["customer_specs"],
        "ticket_name": g["ticket_name"], "ticket_tcqg": g["ticket_tcqg"],
        "cross_check": g["cross_check"], "cross_lp": g["cross_lp"], "monitor_email": g["monitor_email"],
        "need_phone_lookup": g["need_phone_lookup"], "p_count": 0, "p_failed": 0,
        "p_lcv": None, "p_members": None, "p_person": None, "p_status": None, "pre_stop": g["pre_stop"],
    })
    assert (q["lcv_ready"], q["name_lookup_count"]) == (1, 2)
    assert [x["lcv_id"] for x in q["lcv_lookup"]] == [lp1, lp2]

    def _run_multi(lcv_items, name_items=None, *, lcv_report=None, img_mis=0, failed=0):
        if name_items is None:
            name_items = [
                {"totalCount": 1, "items": [{"lcvId": lp1, "name": "Dx Tcqg Data Lc"}]},
                {"totalCount": 1, "items": [{"lcvId": lp2, "name": "Dx Tcqg Data Lc Vnvc"}]},
            ]
        return _derive("s01b_customer_facts", {
            "cc": "", "customers": q["resolved_specs"], "name_lookup": q["name_lookup"],
            "count": len(lcv_items), "failed": failed, "issue_key": "VADS-35727",
            "pre_stop": "", "image_desc_mismatch": img_mis,
            "lcv_items": lcv_items, "lcv_report": lcv_report or [{"status": "succeeded"}] * len(lcv_items),
            "name_items": name_items, "name_report": [{"status": "succeeded"}] * len(name_items),
        })

    ok1 = {"personId": "p1", "lcvId": lp1, "isActive": True, "nationalVaccineCode": "701411420180755"}
    ok2 = {"personId": "p2", "lcvId": lp2, "isActive": True, "nationalVaccineCode": "701130320240072"}
    inact2 = {**ok2, "isActive": False}
    inact1 = {**ok1, "isActive": False}

    # 4) Both active => matched, 2-row evidence table
    both = _run_multi([ok1, ok2])
    assert both["verdict"] == "matched" and len(both["evidence_rows"]) == 2
    assert [r["code"] for r in both["evidence_rows"]] == [lp1, lp2]

    # 5) Mixed (1 active + 1 already_inactive) => matched with mixed overall + 2 rows showing each state
    mixed = _run_multi([ok1, inact2])
    assert mixed["verdict"] == "matched"
    assert [r["state"] for r in mixed["evidence_rows"]] == ["Đang hoạt động", "Đã inactive"]

    # 6) Both inactive => already_inactive
    assert _run_multi([inact1, inact2])["verdict"] == "already_inactive"

    # 7) Priority checks: no_customer, tcqg_mismatch, name_mismatch, image_desc_mismatch, read_failed
    assert _run_multi([ok1, {}])["verdict"] == "no_customer"
    assert _run_multi([ok1, {**ok2, "nationalVaccineCode": "701130320240999"}])["verdict"] == "tcqg_mismatch"
    bad_names = [
        {"totalCount": 1, "items": [{"lcvId": lp1, "name": "Dx Tcqg Data Lc"}]},
        {"totalCount": 1, "items": [{"lcvId": lp2, "name": "Tên Hoàn Toàn Khác"}]},
    ]
    assert _run_multi([ok1, ok2], name_items=bad_names)["verdict"] == "name_mismatch"
    assert _run_multi([ok1, ok2], img_mis=1)["verdict"] == "image_desc_mismatch"
    assert _run_multi([ok1, ok2], lcv_report=[{"status": "succeeded"}, {"status": "failed"}], failed=1)["verdict"] == "read_failed"


def test_a1_too_many_lps_over_10_uses_clear_limit_reply_and_keeps_regular_need_lp():
    eleven = ", ".join(f"LP9000000000000000{i:02d}" for i in range(1, 12))
    got = _facts(f"||*Mô tả*|{eleven} nhờ vô hiệu hóa|")
    assert (got["lp_count"], got["too_many_lps"], got["pre_stop"], got["ready"]) == (11, 1, "need_lp", 0)

    out = _s02d("need_lp", too_many_lps=1, lp_count=11, reporter_name="baobtg")
    assert (out["reply_only"], out["awaiting_requester"], out["handoff_assignee"], out["handoff_confirmed"],
            out["pl"], out["ticket_note"]) == (True, True, None, None, "", "")
    assert "start_on_conclusion" not in out  # #3343
    assert out["reply_text"] == (
        "Dear [~baobtg], ticket hiện có 11 mã LCV, vượt quá giới hạn tối đa 10 mã LCV/ticket. "
        "Nhờ anh/chị tách bớt ticket (tối đa 10 mã LCV/ticket) để hệ thống hỗ trợ kiểm tra lại ạ."
    )
    assert _s02d("need_lp", too_many_lps=1, lp_count=11, reporter_name="")["reply_text"].startswith("Dear anh/chị, ticket hiện có 11 mã LCV")

    # Regular need_lp (e.g. multi-family phone) still keeps the original need_lp flow
    reg = _s02d("need_lp", too_many_lps=0, lp_count=0, reporter_name="baobtg")
    assert (reg["reply_only"], reg["handoff_assignee"], reg["handoff_confirmed"], reg["reply_text"]) == (False, "baobtg", False, "")
    assert "một mã LP" in reg["ticket_note"]


def test_b3_multi_lcv_evidence_tables_and_specific_failed_lcv_replies():
    lp1, lp2 = LP, LP_INACTIVE
    specs = [
        {"lcv_id": lp1, "monitor_email": MONITOR, "name": "Dx Tcqg Data Lc", "tcqg": "701411420180755"},
        {"lcv_id": lp2, "monitor_email": MONITOR, "name": "Dx Tcqg Data Lc Vnvc", "tcqg": "701130320240072"},
    ]
    # 1) s00f_image_check identifies only the mismatched LCV(s)
    ocr = [{"document": {"text": f"Dx Tcqg Data Lc | {lp1} | 701411420180755"}}]
    img = _derive("s00f_image_check", {"lcv_id": "", "ocr": ocr, "ticket_name": "", "ticket_tcqg": "", "customers": specs})
    assert (img["image_desc_mismatch"], img["mismatch_lcvs"]) == (1, [lp2])

    # 2) s01b_customer_facts builds per-row evidence for no_customer & name_mismatch and exports bad_lcvs_text only on >=2 LCVs
    ok1 = {"personId": "p1", "lcvId": lp1, "isActive": True, "nationalVaccineCode": "701411420180755"}
    ok2 = {"personId": "p2", "lcvId": lp2, "isActive": True, "nationalVaccineCode": "701130320240072"}
    base_multi = {
        "cc": "", "customers": specs, "name_lookup": [{"lcv_id": lp1}, {"lcv_id": lp2}],
        "count": 2, "failed": 0, "issue_key": "VADS-35799", "pre_stop": "", "image_desc_mismatch": 0,
        "lcv_report": [{"status": "succeeded"}, {"status": "succeeded"}],
        "name_report": [{"status": "succeeded"}, {"status": "succeeded"}],
        "name_items": [
            {"totalCount": 1, "items": [{"lcvId": lp1, "name": "Dx Tcqg Data Lc"}]},
            {"totalCount": 1, "items": [{"lcvId": lp2, "name": "Dx Tcqg Data Lc Vnvc"}]},
        ],
    }
    nc = _derive("s01b_customer_facts", {**base_multi, "lcv_items": [ok1, {}]})
    assert (nc["verdict"], nc["bad_lcvs"], nc["bad_lcvs_text"], nc["has_evidence"]) == ("no_customer", [lp2], lp2, 1)
    assert nc["evidence_rows"][0]["result"] == "Có trên hệ thống RSA Vaccine"
    assert (nc["evidence_rows"][1]["state"], nc["evidence_rows"][1]["result"], nc["evidence_rows"][1]["tcqg"]) == (
        "Không tìm thấy", "Không tìm thấy trên RSA Vaccine", "—")

    nm = _derive("s01b_customer_facts", {
        **base_multi, "lcv_items": [ok1, ok2],
        "name_items": [
            {"totalCount": 1, "items": [{"lcvId": lp1, "name": "Dx Tcqg Data Lc"}]},
            {"totalCount": 1, "items": [{"lcvId": lp2, "name": "Tên Khác Trên RSA"}]},
        ],
    })
    assert (nm["verdict"], nm["bad_lcvs"], nm["bad_lcvs_text"], nm["has_evidence"]) == ("name_mismatch", [lp2], lp2, 1)
    assert nm["evidence_rows"][1]["result"] == "Tên KH không trùng khớp LCV"
    assert "Tên Khác Trên RSA" not in str(nm["evidence_rows"])  # 0 RSA PII in evidence table

    im = _derive("s01b_customer_facts", {**base_multi, "lcv_items": [ok1, ok2], "image_desc_mismatch": 1, "image_mismatch_lcvs": [lp2]})
    assert (im["verdict"], im["bad_lcvs_text"], im["has_evidence"]) == ("image_desc_mismatch", lp2, 0)

    # Phone-only no_customer (no LCV code) must NOT create a blank evidence table
    phone_404 = _derive("s01b_customer_facts", {
        "cc": "", "count": 0, "failed": 0, "issue_key": "VADS-35799", "pre_stop": "no_customer",
        "rsa_active": None, "rsa_lcv": "", "rsa_person": "", "rsa_status": None, "rsa_tcqg": "",
        "status": "", "ticket_name": "", "ticket_tcqg": "",
    })
    assert (phone_404["verdict"], phone_404["has_evidence"], phone_404["evidence_job"], phone_404["bad_lcvs_text"]) == ("no_customer", 0, [], "")

    # 3) s02d_ticket_text names failed LCV(s) on >=2 LCVs while keeping 1-LCV wording byte-for-byte unchanged
    nc_multi = _s02d("no_customer", bad_lcvs_text=lp2, reporter_name="baobtg")
    assert len(nc_multi["evidence_files"]) == 1
    assert f"theo mã LCV: {lp2} (ảnh kết quả kiểm tra đính kèm)." in nc_multi["reply_text"]
    assert lp2 not in _s02d("no_customer", bad_lcvs_text="", reporter_name="baobtg")["reply_text"]

    nm_multi = _s02d("name_mismatch", bad_lcvs_text=lp2, reporter_name="baobtg")
    assert len(nm_multi["evidence_files"]) == 1
    assert nm_multi["reply_text"] == f"Tên KH không trùng khớp LCV ({lp2}, ảnh kết quả kiểm tra đính kèm), nhờ [~baobtg] kiểm tra lại."
    assert _s02d("name_mismatch", bad_lcvs_text="", reporter_name="baobtg")["reply_text"] == "Tên KH không trùng khớp LCV, nhờ [~baobtg] kiểm tra lại."

    im_multi = _s02d("image_desc_mismatch", bad_lcvs_text=lp2, reporter_name="baobtg")
    assert im_multi["evidence_files"] == []
    assert im_multi["reply_text"] == f"Kiểm tra thông tin hình đính kèm và description đang không khớp chung khách hàng ({lp2}), nhờ [~baobtg] kiểm tra lại"
    assert _s02d("image_desc_mismatch", bad_lcvs_text="", reporter_name="baobtg")["reply_text"] == (
        "Kiểm tra thông tin hình đính kèm và description đang không khớp chung khách hàng, nhờ [~baobtg] kiểm tra lại"
    )

    tc_multi = _s02d("tcqg_mismatch", bad_lcvs_text=lp2, reporter_name="baobtg")
    assert f"mã TCQG trên ticket ({lp2}) đang không khớp" in tc_multi["reply_text"]
