"""#2377 (spec ams-sr-24-01 R-15 / R-16 / R-17, AD-8) — wf_ams_sr_24_1 follows ``ams-e2e-flow-standard.md``.
* R-15 — ONE hand-off per run: W1-02 for the three business conclusions, W1-04 for the two that could not conclude
  (``missing_info`` → ask the requester with ``Dear anh/chị [~reporter],``; ``read_failed`` → tell the Monitor, no greeting).
  A read failure is a system error: it is never put on another person (standard §3), so no PL and no assignee.
* R-16 — ``ams_required_fields`` has the two SR-24.01 rows (the SAME patterns the workflow reads) and W1-01 gives the same
  "complete / missing" verdict as the workflow's own ``s00b_ticket_facts`` on the same ticket text.
* R-17 — every booking line names who created it (``createdBy``, a code; aegis already cut the name).
Offline, no DB: the steps run on the real ``column_derive`` operation and the real W1-01 ``s03r_required`` step.
Red when reverted: the guards (both fire / none fires), the reply columns (empty / wrong greeting), the table rows
(absent), the verdict (W1-01 ≠ workflow), the creator (absent from the line).
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
import pytest
from services.tests.test_ams_2121_sr23_gapfix import _pack, _steps, _table
from services.tests.test_ams_2205_sr2401_pack import UC, WF, _derive, _inv, _s02b, _wf
from services.tests.test_ams_2333_required_data import _run
ROOT = Path(__file__).resolve().parents[2]
BUSINESS = ["no_book", "orphan_book", "book_qty_mismatch", "book_has_transactions"]
CHASE = ["missing_info", "image_desc_mismatch", "read_failed"]
FALLBACK = "105671"
PINS = {
    "ams_required_fields": "1.61.0",
    "wf_ams_w1_01": "1.168.0",
    "ams_w2_conclusions": "1.67.0",
    WF: "1.8.6",
}
ALL = ["missing_info", "read_failed", *BUSINESS]
@pytest.fixture(scope="module")
def lib():
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    return build_context().library
def _s03c(**over) -> dict:
    row = {"issue_key": "TADS-1", "issue_type": "Support Request", "sku": "00001313", "shop": "80006",
           "sku_valid": 1, "shop_valid": 1, "ticket_unread": 0, "ticket_unread_text": "", "stock_sentence": "",
           "booking_sentence": "", "failure_text": "", "check_id": "no_book", "reason": "r", "pl_row": "",
           "assignee_row": "", "epic_row": "", "pl_classify_only_row": False, "reporter": "nv.mau24", "reporter_name": "nvmau02",
           "images_known": 1, "images_ok": 1, "image_count": 2, "min_images": 2, "qty_sentence": "", "has_book": 0,
           "ready": 1, "evidence_ref": "", "evidence_filename": "book-grid-r1.png"}
    row.update(over)
    return _derive("s03c_ticket_text", row)
# ------------------------------------------------------------------------------- R-15: one hand-off per conclusion
@pytest.mark.parametrize("check_id", ALL)
def test_each_conclusion_fires_exactly_one_hand_off(check_id):
    from services.runtime.specs.guard import eval_guard_tristate
    steps = _steps(WF)
    vars_ = {"s03b_conclusion": {"rows_mapped": [{"check_id": check_id}]}}
    to_w102 = eval_guard_tristate(steps["s03d_handoff"]["guard"], vars_)
    to_w104 = eval_guard_tristate(steps["s03e_handoff_w104"]["guard"], vars_)
    assert (to_w102, to_w104) == (check_id in BUSINESS, check_id in CHASE), check_id
@pytest.mark.parametrize(("reporter_name", "reporter", "greeting"), [
    ("nvmau02", "nv.mau24", "Dear anh/chị [~nvmau02],"),
    ("", "nv.mau24", "Dear anh/chị nv.mau24,"),
    ("", "", "Dear anh/chị,"),
])
def test_missing_info_asks_the_requester_and_tags_the_reporter(reporter_name, reporter, greeting):
    d = _s03c(check_id="missing_info", sku="", shop="", sku_valid=0, shop_valid=0,
              reporter_name=reporter_name, reporter=reporter)
    assert d["reply_to"] == "requester" and d["reply_greeting"] == greeting
    assert d["reply_result"] == "Chưa kiểm tra được book vì ticket chưa có mã sản phẩm (MSP) 6–8 chữ số và mã shop 5 chữ số."
    assert d["reply_cause"].split("\n") == ["Mô tả ticket chưa có mã sản phẩm (MSP) 6–8 chữ số.",
                                            "Mô tả ticket chưa có mã shop 5 chữ số."]  # one cause per sentence, named
    assert d["reply_action"] == "Nhờ anh/chị bổ sung mã sản phẩm (MSP) và mã shop vào mô tả ticket."
def test_missing_info_names_only_what_is_missing_and_what_was_read():
    d = _s03c(check_id="missing_info", sku="00001313", shop="8000", sku_valid=1, shop_valid=0)
    assert "sản phẩm" not in d["reply_result"] and "mã shop 5 chữ số" in d["reply_result"]
    assert d["reply_cause"] == "Mô tả ticket chưa có mã shop 5 chữ số (đọc được: 8000)."  # what the ticket had, so the requester sees why
    assert d["reply_action"] == "Nhờ anh/chị bổ sung mã shop vào mô tả ticket."
def test_read_failed_tells_the_monitor_not_the_requester_and_assigns_nobody():
    d = _s03c(check_id="read_failed", failure_text="tồn kho: bị từ chối; giao dịch book: hết thời gian chờ")
    assert d["reply_to"] == "monitor" and d["reply_greeting"] == ""  # no greeting ⇒ W1-04 writes it for the Monitor only
    assert d["reply_result"] == "Quy trình kiểm tra book chưa kết luận được MSP 00001313 tại shop 80006."
    assert d["reply_cause"] == "Chưa đọc được dữ liệu hệ thống tồn kho Long Châu — tồn kho: bị từ chối; giao dịch book: hết thời gian chờ."
    assert d["reply_action"].startswith("Monitor kiểm tra và xử lý") and "chạy lại" in d["reply_action"]
    assert "[~" not in " ".join(str(d[k]) for k in ("reply_result", "reply_cause", "reply_action"))  # the reporter is not tagged
    assert d["handoff_pl"] is None and d["handoff_assignee"] is None  # a system error is never put on a person (standard §3)
def test_read_failed_without_a_reason_still_gives_w1_04_a_cause():
    d = _s03c(check_id="read_failed", failure_text="")
    assert d["reply_cause"] == "Chưa đọc được dữ liệu hệ thống tồn kho Long Châu (không rõ lỗi nào)."  # W1-04 s01b_reply_check drops a run whose cause is empty
@pytest.mark.parametrize("check_id", ["orphan_book", "book_qty_mismatch"])
def test_a_dev_escalation_conclusion_has_no_requester_reply(check_id):
    d = _s03c(check_id=check_id, pl_row="PL5.2")
    assert d["reply_to"] == "" and d["handoff_reply_only"] is False
    assert [d[k] for k in ("reply_greeting", "reply_result", "reply_cause", "reply_action")] == ["", "", "", ""]
@pytest.mark.parametrize("check_id", ["no_book", "book_has_transactions"])
def test_requester_reply_conclusions_use_reply_only_and_tag_reporter(check_id):
    d = _s03c(check_id=check_id, pl_row="PL5.2", epic_row="TADS-29776", pl_classify_only_row=True,
              stock_sentence="Tồn kho mẫu.", booking_sentence="Giao dịch mẫu.", qty_sentence="Khớp.")
    assert d["reply_to"] == "requester" and d["handoff_reply_only"] is True
    assert d["handoff_pl"] is None and d["handoff_epic"] is None and d["handoff_assignee"] is None
    assert d["handoff_pl_classify_only"] is False
    assert d["reply_greeting"] == "Dear anh/chị [~nvmau02],"
    assert d["reply_result"].strip() and d["reply_cause"].strip() and d["reply_action"].strip()
@pytest.mark.parametrize("check_id", CHASE)
def test_w1_04_is_never_given_an_empty_result_or_cause_or_a_jira_status_name(check_id):
    """Standard §5.2 (s01b_reply_check): result / cause empty ⇒ the run is dropped; a Jira status name ⇒ not sent."""
    d = _s03c(check_id=check_id, failure_text="giao dịch book: lỗi kết nối", sku="", shop="", sku_valid=0, shop_valid=0)
    for key in ("reply_result", "reply_cause", "reply_action", "reply_greeting"):
        assert not re.search(r"\b\d{1,2}\. [A-Z][a-z]", d[key]), (key, d[key])
    assert d["reply_result"].strip() and d["reply_cause"].strip()
def test_the_w1_04_hand_off_reads_the_reply_columns_of_the_derived_step():
    h = _steps(WF)["s03e_handoff_w104"]["params"]["handoff_inputs"]
    derived = {x["as"] for x in _steps(WF)["s03c_ticket_text"]["params"]["derivations"]}
    for key, col in (("result", "reply_result"), ("cause", "reply_cause"), ("requester_action", "reply_action"),
                     ("greeting", "reply_greeting"), ("reply_body", "reply_text")):
        assert h[key] == "${s03c_ticket_text.rows_derived.0." + col + "}" and col in derived
    h2 = _steps(WF)["s03d_handoff"]["params"]["handoff_inputs"]
    for key, col in (("reply_text", "reply_text"), ("team_comment", "team_comment"),
                     ("skip_narrative", "handoff_skip_narrative"),
                     ("awaiting_requester", "handoff_reply_only")):
        assert h2[key] == "${s03c_ticket_text.rows_derived.0." + col + "}" and col in derived
    assert "awaiting_requester" in _steps(WF)["s03d_handoff"]["params"]["business_keys"]


@pytest.mark.parametrize("check_id", ["orphan_book", "book_qty_mismatch"])
@pytest.mark.parametrize(("issue_type", "opening"), [
    ("Support Request", "Nhờ {assignee} hỗ trợ yêu cầu này giúp AMS ạ."),
    ("Incident", "Nhờ team dự án của {assignee} kiểm tra và xử lý giúp AMS case này ạ."),
])
def test_step6_escalation_uses_ams_team_comment_template(check_id, issue_type, opening):
    d = _s03c(check_id=check_id, issue_type=issue_type, pl_row="PL5.2",
              stock_sentence="Tồn kho mẫu.", booking_sentence="Giao dịch mẫu.", qty_sentence="Lệch số lượng.")
    assert d["handoff_skip_narrative"] is True and d["reply_text"] == ""
    assert d["team_comment"].splitlines()[0] == opening
    assert "Tồn kho mẫu." in d["team_comment"] and "Kết luận: r." in d["team_comment"]


def test_step8_mismatch_reply_uses_ams_comment_template():
    d_nb = _s03c(check_id="no_book", stock_sentence="Tồn kho mẫu.")
    assert d_nb["reply_text"] == (
        "Dear anh/chị [~nvmau02], hiện AMS kiểm tra tồn kho MSP 00001313 tại shop 80006 "
        "không còn số lượng bị book (đã đặt = 0). Nhờ anh/chị kiểm tra lại màn hình tồn kho ạ."
    )
    assert d_nb["handoff_reply_only"] is True and d_nb["handoff_skip_narrative"] is False and d_nb["team_comment"] == ""

    d_tx = _s03c(check_id="book_has_transactions", stock_sentence="Tồn kho mẫu.", booking_sentence="Giao dịch mẫu.", qty_sentence="Khớp.")
    want = (
        "Nhờ [~nvmau02] check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. "
        "Nếu vẫn tiếp tục có nhu cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh đính kèm cho chính xác ạ."
    )
    assert d_tx["reply_text"].splitlines()[0] == want
    assert d_tx["handoff_reply_only"] is True and d_tx["handoff_skip_narrative"] is False and d_tx["team_comment"] == ""


def test_step8_missing_info_uses_ams_template_for_support_request_and_incident():
    sr = _s03c(check_id="missing_info", issue_type="Support Request", sku="", shop="", sku_valid=0, shop_valid=0)
    assert sr["reply_text"] == (
        "Nhờ [~nvmau02] cung cấp thêm thông tin mã sản phẩm (MSP) 6–8 chữ số và mã shop 5 chữ số "
        "cho yêu cầu này trước khi thực hiện trên hệ thống."
    )
    inc = _s03c(check_id="missing_info", issue_type="Incident", sku_valid=1, shop_valid=1, images_ok=0, image_count=1)
    assert inc["reply_text"] == (
        "Nhờ [~nvmau02] cung cấp thêm giúp AMS hình ảnh/video thao tác vấn đề đang gặp phải "
        "để thuận tiện cho việc kiểm tra và tái hiện lỗi lại trên hệ thống. (ảnh đính kèm (hiện có 1, cần tối thiểu 2))"
    )
    rf = _s03c(check_id="read_failed", failure_text="tồn kho: lỗi kết nối")
    assert rf["reply_text"] == "" and rf["team_comment"] == ""


def test_msp_and_shop_are_read_from_human_comments_and_bot_comments_are_ignored():
    base = {
        "summary": "Hỗ trợ check book MSP: 00006938",
        "description": "Nhờ kiểm tra giúp ạ",
        "created": "2026-11-15T18:54:01.000+0700",
        "created_iso": "2026-11-15T18:54:01.000+0700",
        "sku_input": "",
        "shop_input": "",
        "ticket_error": "",
        "monitor_email": "mon@example.com",
        "attachments": _images(2),
    }
    # 1. User replies with labeled shop in comment (after W1-01 bot comment) -> extracted cleanly
    d1 = _derive("s00b_ticket_facts", {
        **base,
        "comments": [
            {"author": "ngannn", "body": "baobtg AMS đã tiếp nhận ticket TADS-68723. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: thiếu mã shop 5 chữ số."},
            {"author": "baobtg", "body": "Mã shop: 80006 ạ"},
        ],
    })
    assert (d1["sku"], d1["shop"], d1["info_ok"]) == ("00006938", "80006", 1)

    # 2. User replies with bare 5-digit shop code -> extracted, while Jira key TADS-68723 is never mistaken for shop
    d2 = _derive("s00b_ticket_facts", {
        **base,
        "comments": [
            {"author": "ngannn", "body": "baobtg AMS đã tiếp nhận ticket TADS-68723. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: thiếu mã shop 5 chữ số."},
            {"author": "baobtg", "body": "80006"},
        ],
    })
    assert (d2["sku"], d2["shop"], d2["info_ok"]) == ("00006938", "80006", 1)

    d_ticket_key = _derive("s00b_ticket_facts", {
        **base,
        "comments": [
            {"author": "baobtg", "body": "Xem giúp em ticket TADS-68723 nhé"},
        ],
    })
    assert d_ticket_key["shop"] == "" and d_ticket_key["shop_valid"] == 0

    # 3. Labeled comment overrides wrong MSP / shop in description; newest comment wins; bot comment with old numbers ignored
    d3 = _derive("s00b_ticket_facts", {
        **base,
        "summary": "Hỗ trợ check book MSP: 00006938. Shop: 80938",
        "comments": [
            {"author": "ngannn", "body": "Nhờ [~baobtg] check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống.\nTồn kho MSP 00006938 tại shop 80938: không có dòng tồn nào."},
            {"author": "baobtg", "body": "Xin lỗi gửi nhầm, MSP: 00007748, Mã shop: 80605"},
            {"author": "baobtg", "body": "Đính chính lại MSP: 00001313, Mã shop: 80006 ạ"},
        ],
    })
    assert (d3["sku"], d3["shop"], d3["info_ok"]) == ("00001313", "80006", 1)

    # 4. Typed chat input still takes top priority over comment
    d4 = _derive("s00b_ticket_facts", {
        **base,
        "sku_input": "00009999",
        "shop_input": "99242",
        "comments": [{"author": "baobtg", "body": "MSP: 00001313, Mã shop: 80006"}],
    })
    assert (d4["sku"], d4["shop"]) == ("00009999", "99242")


def test_image_ocr_vs_description_match_and_fail_open():
    lookup_in = [{"sku": "00006938", "shop": "80006"}]
    # 1. Both MSP and shop present in OCR -> matches, lookup proceeds
    ok = _derive("s00f_image_check", {
        "sku": "00006938", "shop": "80006", "lookup_in": lookup_in,
        "ocr": [{"document": {"text": "80006 - LC HCM 72 Tan My | STUGERON 25 | 00006938"}}],
    })
    assert (ok["has_ocr_text"], ok["sku_ok"], ok["shop_ok"], ok["image_desc_mismatch"]) == (1, 1, 1, 0)
    assert ok["lookup"] == lookup_in

    # 2. OCR has wrong MSP -> image_desc_mismatch, lookup cleared so RSA is not called
    bad_sku = _derive("s00f_image_check", {
        "sku": "00006938", "shop": "80006", "lookup_in": lookup_in,
        "ocr": [{"document": {"text": "80006 - LC HCM | MSP 00001313"}}],
    })
    assert (bad_sku["sku_ok"], bad_sku["shop_ok"], bad_sku["image_desc_mismatch"]) == (0, 1, 1)
    assert bad_sku["mismatch_detail"] == "Mã sản phẩm (MSP)" and bad_sku["lookup"] == []

    # 3. OCR has wrong shop -> image_desc_mismatch
    bad_shop = _derive("s00f_image_check", {
        "sku": "00006938", "shop": "80006", "lookup_in": lookup_in,
        "ocr": [{"document": {"text": "80938 - LC HCM | MSP 00006938"}}],
    })
    assert (bad_shop["sku_ok"], bad_shop["shop_ok"], bad_shop["image_desc_mismatch"]) == (1, 0, 1)
    assert bad_shop["mismatch_detail"] == "Mã shop" and bad_shop["lookup"] == []

    # 3b. Cross-image mismatch (TADS-69042): image 1 has right shop / wrong MSP, image 2 has right MSP / wrong shop -> pair_ok == 0 -> mismatch
    cross = _derive("s00f_image_check", {
        "sku": "00006938", "shop": "80006", "lookup_in": lookup_in,
        "ocr": [
            {"document": {"text": "80006 - LC HCM | MSP 00001313"}},
            {"document": {"text": "80938 - LC HCM | MSP 00006938"}},
        ],
    })
    assert (cross["sku_ok"], cross["shop_ok"], cross["pair_ok"], cross["image_desc_mismatch"]) == (1, 1, 0, 1)
    assert "cùng một hình ảnh" in cross["mismatch_detail"] and cross["lookup"] == []

    # 4. OCR unreadable / empty -> fail-open (never blocks valid tickets or offline golden runs)
    no_ocr = _derive("s00f_image_check", {"sku": "00006938", "shop": "80006", "lookup_in": lookup_in, "ocr": []})
    assert (no_ocr["has_ocr_text"], no_ocr["image_desc_mismatch"]) == (0, 0) and no_ocr["lookup"] == lookup_in

    # 5. Reply text for image_desc_mismatch follows AMS Step 8 template
    rep = _s03c(check_id="image_desc_mismatch", image_mismatch_detail="Mã sản phẩm (MSP)")
    assert rep["reply_to"] == "requester" and rep["handoff_pl"] is None and rep["team_comment"] == ""
    assert rep["reply_text"] == (
        "Nhờ [~nvmau02] check lại thông tin báo lỗi đang không khớp giữa mô tả và hình ảnh đính kèm "
        "(Mã sản phẩm (MSP)). Nếu vẫn tiếp tục có nhu cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ "
        "upload lại hình ảnh đính kèm cho chính xác ạ."
    )
# ------------------------------------------------------------------------------- R-16: ams_required_fields
def _w1_rows() -> list[dict]:
    w1 = json.loads((ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(t for t in w1["tables"] if t["name"] == "ams_required_fields")["rows"]
def _workflow_regex(column: str) -> str:
    """The regex literal inside the workflow's own ``regex_extract`` (capture group dropped) — THE one pattern."""
    expr = next(x["expr"] for x in _steps(WF)["s00b_ticket_facts"]["params"]["derivations"] if x["as"] == column)
    literal = re.search(r"regex_extract\(col\['key'\], '(.+)', 1\)", expr).group(1).replace("\\\\", "\\")
    return literal.replace("(\\d{6,8})", "\\d{6,8}").replace("(\\d{5})", "\\d{5}")
def test_sr_24_01_has_the_three_required_rows_with_the_workflows_own_patterns():
    rows = {r["field"]: r for r in _w1_rows() if r["use_case"] == UC}
    assert set(rows) == {"sku", "shop", "image"}
    assert rows["sku"]["pattern"] == _workflow_regex("sku_ticket") and rows["shop"]["pattern"] == _workflow_regex("shop_ticket")
    for k in ("sku", "shop"):
        assert rows[k]["source"] == "text" and rows[k]["ask"].startswith("thiếu ") and rows[k]["label"]
    assert rows["image"]["source"] == "image_attachment" and rows["image"]["label"]
    assert "2 ảnh" in rows["image"]["ask"] and rows["image"]["ask"].startswith("thiếu ")  # the count the workflow's min_images states
def test_required_fields_and_w1_01_versions_are_pinned():
    w1 = json.loads((ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert next(t for t in w1["tables"] if t["name"] == "ams_required_fields")["version"] == PINS["ams_required_fields"]
    assert next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == PINS["wf_ams_w1_01"]
    assert _wf()["version"] == PINS[WF]
def _images(n: int) -> list[dict]:
    return [{"id": str(i), "filename": f"loi-{i}.png", "mime_type": "image/png"} for i in range(n)]
@pytest.mark.parametrize(("case", "description", "images", "complete"), [
    ("table_form", "|h3. +_*Mã shop*_+|80006|\r\n|h3. _*MSP*_|00001313|\r\n|h3. +_*Mô tả lỗi*_+|không thấy lệnh book|", 2, 1),
    ("words", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 2, 1),
    ("shop_missing", "MSP 00001313 bị book nhưng không thấy phiếu book", 2, 0),
    ("msp_missing", "Mã shop 80006, không thấy phiếu book ở màn check book", 2, 0),
    ("both_missing", "MSP bị book mà không thấy phiếu", 2, 0),
    ("msp_nine_digits", "MSP 000013130 shop 80006", 2, 0),
    ("msp_five_digits", "MSP 13130 shop 80006", 2, 0),
    ("shop_four_digits", "MSP 00001313 shop 8000", 2, 0),
    ("no_image", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 0, 0),
    pytest.param("one_image", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 1, 0, marks=pytest.mark.xfail(
        strict=True, reason="K2 (unverified): the library check ams_ticket_required_check counts >= 1 image, W1-01 lets 1 image through; the workflow asks for the 2nd")),
    ("two_images", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 2, 1),
    ("three_images", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 3, 1),
])
def test_w1_01_and_the_workflow_give_the_same_verdict_on_the_same_ticket(lib, case, description, images, complete):
    """W1-01 branch B asks before the use case; the workflow's ``info_ok`` / ``images_ok`` must agree, or one of them asks twice / never."""
    atts = _images(images)
    w1 = _run(lib, UC, text=description, attachments=atts)["s03r_required"]["rows_derived"][0]
    own = _derive("s00b_ticket_facts", {
        "summary": "Ticket mẫu", "description": description, "created": "2026-11-15T18:54:01.000+0700",
        "created_iso": "2026-11-15T18:54:01.000+0700", "sku_input": "", "shop_input": "", "ticket_error": "",
        "monitor_email": "mon@example.com", "attachments": atts})
    assert (int(w1["complete"]), int(own["info_ok"] * own["images_ok"])) == (complete, complete), (case, w1["missing_text"])
    assert own["image_count"] == images
    assert ("ảnh" in w1["missing_text"]) == (own["images_ok"] == 0), (case, w1["missing_text"])  # the image verdict, from the same source
    if not complete:
        assert w1["missing_text"], case  # W1-01 has a sentence to ask with (the row's ``ask``)
def test_the_workflow_asks_for_a_second_image_when_w1_01_let_one_through():
    own = _derive("s00b_ticket_facts", {
        "summary": "Ticket mẫu", "description": "MSP 00001313 shop 80006", "created": "2026-11-15T18:54:01.000+0700",
        "created_iso": "2026-11-15T18:54:01.000+0700", "sku_input": "", "shop_input": "", "ticket_error": "",
        "monitor_email": "mon@example.com", "attachments": _images(1)})
    assert (own["info_ok"], own["image_count"], own["images_ok"]) == (1, 1, 0)


def test_w1_01_accepts_bare_5_digit_shop_comment_and_ignores_jira_key(lib):
    # User replies with bare 5-digit shop code on its own line (TADS-69107) -> W1-01 marks complete=1
    w1_ok = _run(
        lib, UC, text="MSP 00006938 bị book, không thấy phiếu.",
        attachments=_images(2), comments=[{"body": "80006"}],
    )["s03r_required"]["rows_derived"][0]
    assert int(w1_ok["complete"]) == 1 and w1_ok["missing_text"] == ""

    # A Jira key or employee code inline in a sentence is NEVER mistaken for a shop code
    w1_no = _run(
        lib, UC, text="MSP 00006938 bị book, không thấy phiếu.",
        attachments=_images(2), comments=[{"body": "Xem giúp em ticket TADS-69107 nhé"}],
    )["s03r_required"]["rows_derived"][0]
    assert int(w1_no["complete"]) == 0 and "mã shop" in w1_no["missing_text"]
# ------------------------------------------------------------------------------- R-17: who made the booking
def test_every_booking_line_names_its_creator_by_code_only():
    d = _s02b(inv_items=_inv(40), bk_items=[
        {"transName": "Bán hàng đơn hàng", "transNum": "N1", "transType": 1, "quantity": 3,
         "createdDate": "2026-10-01T03:00:00.000+00:00", "createdBy": "E12345"},
        {"transName": "LCNB", "transNum": "N2", "transType": 5, "quantity": 9,
         "createdDate": "2026-10-02T03:00:00.000+00:00", "createdBy": "E67890"}])
    assert [line.endswith(s) for line, s in zip(d["txn_lines"], (", người tạo E12345", ", người tạo E67890"), strict=True)] == [True, True]
    assert "createdByName" not in json.dumps(_wf(), ensure_ascii=False)  # aegis cut the person's name; the workflow never asks for it
def test_a_line_without_a_creator_does_not_invent_one():
    d = _s02b(inv_items=_inv(40), bk_items=[{"transName": "LCNB", "transNum": "N2", "transType": 5, "quantity": 9,
                                              "createdDate": "2026-10-02T03:00:00.000+00:00"}])
    assert "người tạo" not in d["txn_lines"][0]
def test_the_conclusion_table_sends_both_book_conclusions_to_pl5_2_with_nobody_in_the_data():
    """Phương án 1: orphan_book + book_qty_mismatch → PL5.2 (in_masterdata=True, W1-02 resolves PIC); book_has_transactions (match) → no PL."""
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == UC}
    assert (rows["orphan_book"]["pl"], rows["orphan_book"]["assignee"], rows["orphan_book"]["epic"], rows["orphan_book"]["pl_classify_only"], rows["orphan_book"]["in_masterdata"]) == ("PL5.2", "", "TADS-8763", False, True)
    assert (rows["book_qty_mismatch"]["pl"], rows["book_qty_mismatch"]["assignee"], rows["book_qty_mismatch"]["epic"], rows["book_qty_mismatch"]["pl_classify_only"], rows["book_qty_mismatch"]["in_masterdata"]) == ("PL5.2", "", "TADS-29776", False, True)
    for cid in ("book_has_transactions", "no_book"):
        assert (rows[cid]["pl"], rows[cid]["assignee"], rows[cid]["epic"], rows[cid]["pl_classify_only"], rows[cid]["in_masterdata"]) == ("PL5.2", "", "TADS-29776", True, True), cid
    for cid in ("read_failed", "missing_info"):
        assert (rows[cid]["pl"], rows[cid]["assignee"], rows[cid]["epic"], rows[cid]["in_masterdata"]) == ("", "", "", True), cid
    assert _table("ams_w2_conclusions")["version"] == PINS["ams_w2_conclusions"]
@pytest.mark.parametrize("check_id", ["orphan_book", "book_qty_mismatch"])
def test_handoff_assignee_is_none_for_pl52_so_w102_resolves_pic_from_masterdata(check_id):
    d = _s03c(check_id=check_id, pl_row="PL5.2", assignee_row="")
    assert d["handoff_pl"] == "PL5.2" and d["handoff_assignee"] is None
def test_handoff_assignee_is_none_without_a_pl():
    d = _s03c(check_id="no_book", pl_row="")
    assert d["handoff_pl"] is None and d["handoff_assignee"] is None
def test_evidence_files_is_empty_without_an_image_and_one_file_with_it():
    assert list(_s03c(check_id="orphan_book", has_book=1, evidence_ref="")["evidence_files"]) == []
    assert _s03c(check_id="orphan_book", has_book=1, evidence_ref="")["evidence_missing"] == 1
    d = _s03c(check_id="orphan_book", has_book=1, evidence_ref="ref-1")
    assert [(f["ref"], f["filename"]) for f in d["evidence_files"]] == [("ref-1", "book-grid-r1.png")] and d["evidence_missing"] == 0
def _qty(whs_order: float, txns: list, **over) -> str:
    items = [{"whsCode": "W1", "whsName": "Kho 1", "quantityOrder": whs_order}]
    return _s02b(inv_items=items, bk_items=txns, page_size=200, images_ok=1, **over)["qty_status"]
def _txn(n, q="1", whs="W1") -> dict:
    t = {"transNum": f"N{n}", "transName": "Bán hàng", "transType": 1, "whsCode": whs, "createdDate": "2026-10-01T03:00:00.000+00:00"}
    return t if q is None else {**t, "quantity": q}
def test_qty_status_offline_has_the_five_states():
    assert _qty(0, []) == "n/a"
    assert _qty(5, [_txn(1, "2"), _txn(2, "3")]) == "match"
    assert _qty(5, [_txn(1, "2")]) == "mismatch"
    assert _qty(200, [_txn(n) for n in range(200)]) == "partial"
    assert _qty(5, [_txn(1, None)]) == "missing_data"
@pytest.mark.parametrize(("n", "rows", "tail"), [(1, 1, None), (20, 20, None), (21, 21, "Còn 1 giao dịch khác"),
                                                (200, 21, "Còn 180 giao dịch khác")])
def test_the_evidence_image_shows_at_most_20_transactions_and_the_verdict_still_reads_them_all(n, rows, tail):
    """#2466 (run_ba1f4ffa6a734db4, TADS-67560): one image row per transaction (up to 200) made the image too big for the
    attachment gateway (413). The image keeps the 20 newest + one «Còn N giao dịch khác» row; the count and the quantity
    check still read every transaction (INC-15.1: the image is a window, the decision reads the full data)."""
    items = [{"whsCode": "W1", "whsName": "Kho 1", "quantityOrder": n}]
    d = _s02b(inv_items=items, bk_items=[_txn(i) for i in range(n)], page_size=200, images_ok=1)
    ev = d["evidence_job"][0]["rows"]
    assert (d["evidence_max_rows"], d["txn_count"], len(ev)) == (20, n, rows)
    assert [r["code"] for r in ev[:min(n, 20)]] == [f"N{i}" for i in range(min(n, 20))]  # newest first, as read
    if tail is None:
        assert not ev[-1]["kind"].startswith("Còn ")
    else:
        assert ev[-1]["kind"] == tail + ", xem đủ ở trang lượt chạy" and ev[-1]["code"] == ""
    assert d["qty_status"] == ("partial" if n >= 200 else "match")  # the reconciliation counted all n, not the 20 shown
@pytest.mark.parametrize(("case", "shop", "status"), [
    ("c_no_book_typed_inputs_win", "99242", "n/a"), ("d_book_has_transactions", "99243", "mismatch"),
    ("t_qty_matches_the_warehouse_total", "99244", "match"), ("v_qty_partial_when_the_page_is_full", "99246", "partial"),
    ("w_qty_missing_data_is_not_a_verdict", "99247", "missing_data")])
def test_qty_status_per_golden_shop(case, shop, status):
    """Golden runs the finished pack: red until task 5.1."""
    from services.tests.test_ams_2205_sr2401_pack import _value
    assert _value(case, "outputs.s00b_ticket_facts.rows_derived.0.shop") == shop
    assert _value(case, "outputs.s02b_check.rows_derived.0.qty_status") == status
# ------------------------------------------------------------------------------- R-15 on the golden engine (ci #2352: run_faults)
W104 = "outputs.s03e_handoff_w104.target_workflow"
def test_a_system_fault_on_the_read_holds_the_w1_04_hand_off_the_platform_decides_not_the_pack():
    """#2352: a 504 is a SYSTEM fault: the pack still concludes ``read_failed`` (and writes its reply), but the run is
    failed and the hand-off is held (tab «Chạy lỗi»). The decision is the platform's (``run_faults``), never the pack's."""
    from services.tests.test_ams_2205_sr2401_pack import _value
    cid = "e_read_failed_504_is_not_orphan"
    assert _value(cid, "outputs.s03a_detect.decisions.0.check_id") == "read_failed"
    assert _value(cid, "run.status") == "failed" and _value(cid, "steps.s03e_handoff_w104.status") == "failed"
    assert _value(cid, W104) is None and _value(cid, "steps.s03d_handoff.status") == "skipped"
def test_a_business_answer_on_the_stock_read_still_reaches_the_monitor_through_w1_04():
    from services.tests.test_ams_2205_sr2401_pack import _value
    cid = "j_business_answer_on_the_stock_read_still_reaches_the_monitor"
    assert _value(cid, "outputs.s03a_detect.decisions.0.check_id") == "read_failed"
    assert _value(cid, "run.status") == "succeeded"  # the source system ANSWERED (403): not a platform fault, nothing is held
    assert _value(cid, W104) == "wf_ams_w1_04" and _value(cid, "steps.s03d_handoff.status") == "skipped"
    assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.reply_greeting") in ("", None)  # the Monitor, not the reporter
    assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.handoff_assignee") is None  # nobody is assigned (standard §3)
def test_the_missing_info_cases_ask_the_requester_through_w1_04_and_never_through_w1_02():
    from services.tests.test_ams_2205_sr2401_pack import _value
    for cid in ("a_missing_msp_and_shop_asks_back", "g_shop_missing_asks_back_without_reading"):
        assert _value(cid, W104) == "wf_ams_w1_04" and _value(cid, "steps.s03d_handoff.status") == "skipped", cid
        assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.reply_greeting") == "Dear anh/chị nv.mau24,", cid
        assert _value(cid, "run.status") == "succeeded", cid


# ------------------------------------------------------------------------------- v1.8.0: multi-MSP / multi-shop (max 10 pairs)
def _facts(summary: str, description: str, comments: list[dict] | None = None, **over) -> dict:
    row = {
        "summary": summary,
        "description": description,
        "created": "2026-11-15T18:54:01.000+0700",
        "created_iso": "2026-11-15T18:54:01.000+0700",
        "sku_input": "",
        "shop_input": "",
        "ticket_error": "",
        "monitor_email": "mon@example.com",
        "attachments": _images(2),
        "comments": comments or [],
    }
    row.update(over)
    return _derive("s00b_ticket_facts", row)


def test_multi_msp_multi_shop_parsing_dedup_cap_at_10_and_formats():
    # 1. Multi-line multi-shop pairs
    d1 = _facts(
        "Hỗ trợ check book nhiều MSP",
        "MSP: 00006938 - Shop: 80006\nMSP: 00001313 - Shop: 80938\nMSP: 00006938 - Shop: 80006",
    )
    assert d1["pairs"] == [{"sku": "00006938", "shop": "80006"}, {"sku": "00001313", "shop": "80938"}]
    assert d1["n_pairs"] == 2 and d1["skipped_pairs"] == [] and len(d1["lookup"]) == 2
    assert (d1["sku"], d1["shop"], d1["info_ok"]) == ("00006938", "80006", 1)

    # 2. Multiple MSPs at 1 shop (comma-separated, even when summary mentions first pair)
    d2 = _facts(
        "Check book MSP 00006938 shop 80006",
        "|Mã shop|80006|\n|MSP|00006938, 00001313, 00007748|",
    )
    assert d2["pairs"] == [
        {"sku": "00006938", "shop": "80006"},
        {"sku": "00001313", "shop": "80006"},
        {"sku": "00007748", "shop": "80006"},
    ]

    # 3. Single MSP at multiple shops
    d3 = _facts("Check book", "MSP: 00006938\nMã shop: 80006, 80938")
    assert d3["pairs"] == [{"sku": "00006938", "shop": "80006"}, {"sku": "00006938", "shop": "80938"}]

    # 4. Jira table format with header row
    d4 = _facts("Check book", "|MSP|Mã shop|\n|00006938|80006|\n|00001313|80938|")
    assert d4["pairs"] == [{"sku": "00006938", "shop": "80006"}, {"sku": "00001313", "shop": "80938"}]

    # 5. Cap at 10 distinct pairs (12 given -> 10 kept, 2 skipped)
    lines = "\n".join(f"MSP: 000010{i:02d} - Shop: 800{i:02d}" for i in range(12))
    d5 = _facts("Check book 12 MSP", lines)
    assert d5["n_pairs"] == 10 and len(d5["lookup"]) == 10 and len(d5["skipped_pairs"]) == 2
    assert d5["skipped_pairs"] == [{"sku": "00001010", "shop": "80010"}, {"sku": "00001011", "shop": "80011"}]

    # 6. Newest human correction comment overrides older typo comment cleanly (without merging old typo)
    d6 = _facts(
        "Check book MSP: 00006938. Shop: 80938",
        "Mô tả ban đầu",
        comments=[
            {"author": "baobtg", "body": "Nhầm, MSP: 00007748 - Shop: 80605"},
            {"author": "baobtg", "body": "Đính chính lại:\nMSP: 00001313 - Shop: 80006\nMSP: 00002400 - Shop: 80938"},
        ],
    )
    assert d6["pairs"] == [{"sku": "00001313", "shop": "80006"}, {"sku": "00002400", "shop": "80938"}]


def test_multi_pair_s02b_aggregation_priority_and_combined_evidence():
    pairs = [
        {"sku": "00006938", "shop": "80006"},
        {"sku": "00001313", "shop": "80938"},
    ]
    # 1. Mixed: orphan_book + no_book -> overall orphan_book (has_book=1, txn_count=0, qty_status=mismatch)
    d_mix = _s02b(
        lookup=pairs,
        inv_all_items=[{"items": _inv(40)}, {"items": _inv(0)}],
        inv_all_reports=[{"status": "succeeded"}, {"status": "succeeded"}],
        bk_all_items=[{"items": []}, {"items": []}],
        bk_all_reports=[{"status": "succeeded"}, {"status": "succeeded"}],
        skipped_pairs=[{"sku": "00009999", "shop": "80111"}],
    )
    assert (d_mix["multi_mode"], d_mix["read_failed"], d_mix["has_book"], d_mix["txn_count"], d_mix["qty_status"]) == (1, 0, 1, 0, "mismatch")
    assert "MSP 00006938 · Shop 80006" in d_mix["stock_sentence"] and "nghi book mồ côi" in d_mix["stock_sentence"]
    assert "MSP 00001313 · Shop 80938" in d_mix["stock_sentence"] and "không còn book" in d_mix["stock_sentence"]
    assert "bỏ qua 1 cặp: 00009999/80111" in d_mix["stock_sentence"]
    assert len(d_mix["evidence_job"]) == 1 and "[00006938/80006]" in d_mix["evidence_job"][0]["rows"][0]["kind"]

    # 2. Mixed: no_book + read_failed -> overall read_failed (never hides a read error as no_book)
    d_rf = _s02b(
        lookup=pairs,
        inv_all_items=[{"items": _inv(0)}, {}],
        inv_all_reports=[{"status": "succeeded"}, {"status": "error", "reason": "timeout"}],
        bk_all_items=[{"items": []}, {"items": []}],
        bk_all_reports=[{"status": "succeeded"}, {"status": "succeeded"}],
    )
    assert (d_rf["read_failed"], d_rf["has_book"]) == (1, 0)
    assert "00001313/Shop 80938" in d_rf["failure_text"]

    # 3. Mixed: no_book + book_has_transactions (match) -> overall book_has_transactions (qty_status=match)
    d_ok = _s02b(
        lookup=pairs,
        inv_all_items=[{"items": _inv(0)}, {"items": [{"whsCode": "W1", "whsName": "Kho 1", "quantityOrder": 5}]}],
        inv_all_reports=[{"status": "succeeded"}, {"status": "succeeded"}],
        bk_all_items=[{"items": []}, {"items": [_txn(1, "5", "W1")]}],
        bk_all_reports=[{"status": "succeeded"}, {"status": "succeeded"}],
    )
    assert (d_ok["read_failed"], d_ok["has_book"], d_ok["txn_count"], d_ok["qty_status"]) == (0, 1, 1, "match")

    # 4. Multi-pair OCR check passes when at least one (sku, shop) pair appears together on an image
    ocr_ok = _derive("s00f_image_check", {
        "sku": "00006938", "shop": "80006", "pairs": pairs, "lookup_in": pairs,
        "ocr": [{"document": {"text": "80938 - LC HCM | MSP 00001313"}}],
    })
    assert (ocr_ok["pair_ok"], ocr_ok["image_desc_mismatch"], len(ocr_ok["lookup"])) == (1, 0, 2)

    # 5. Multi-pair s03c_ticket_text names pair count in ticket_sentence and reply_result
    t_multi = _s03c(check_id="no_book", n_pairs=2, pairs_label="00006938/80006, 00001313/80938")
    assert "2 cặp MSP/Shop (00006938/80006, 00001313/80938)" in t_multi["ticket_sentence"]
    assert "2 cặp MSP/Shop (00006938/80006, 00001313/80938)" in t_multi["reply_result"]


def test_multi_msp_multi_shop_golden_case_runs_end_to_end():
    from services.tests.test_ams_2205_sr2401_pack import _value
    cid = "y_multi_msp_multi_shop_mixed_orphan_and_no_book"
    assert _value(cid, "run.status") == "succeeded"
    assert _value(cid, "calls.lc-inventory-read.getInventoryItemsShops") == 2
    assert _value(cid, "calls.lc-booking-read.getBookingTransactionBySkuWhsCode") == 2
    assert _value(cid, "outputs.s00b_ticket_facts.rows_derived.0.n_pairs") == 2
    assert _value(cid, "outputs.s03a_detect.decisions.0.check_id") == "orphan_book"
    assert _value(cid, "outputs.s03d_handoff.target_workflow") == "wf_ams_w1_02"
    assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.evidence_files.0.ref") is not None


def test_comment_pair_overrides_stale_w1_01_shop_code_handoff():
    """TADS-69162: W1-01 forwards shop_code from Description (80938) with empty sku_code; a newer user comment
    naming both MSP and shop (MSP 00001313 shop 80006) must win instead of pairing 00001313 with stale 80938."""
    d = _derive("s00b_ticket_facts", {
        "summary": "[AI-TEST][SR-24.01] Demo 2b - Không còn book (MSP: 00006938, Shop: 80938)",
        "description": "|*Mã shop*|80938|\n|*MSP*|00006938|",
        "created": "2026-12-17T22:16:00.000+0700",
        "created_iso": "2026-12-17T22:16:00.000+0700",
        "sku_input": "",
        "shop_input": "80938",
        "ticket_error": "",
        "monitor_email": "mon@example.com",
        "attachments": _images(3),
        "comments": [{"body": "MSP 00001313 shop 80006"}],
    })
    assert d["pairs"] == [{"sku": "00001313", "shop": "80006"}]
    assert (d["sku"], d["shop"], d["from_comment"]) == ("00001313", "80006", 1)


def test_ocr_is_skipped_when_msp_or_shop_comes_from_comment():
    base = {
        "summary": "Hỗ trợ check book MSP: 00006938. Shop: 80938",
        "description": "|*Mã shop*|80938|\n|*MSP*|00006938|",
        "created": "2026-12-17T22:16:00.000+0700",
        "created_iso": "2026-12-17T22:16:00.000+0700",
        "sku_input": "",
        "shop_input": "",
        "ticket_error": "",
        "monitor_email": "mon@example.com",
        "attachments": _images(2),
    }
    # 1. Comment with new MSP or shop -> from_comment = 1 -> s00c.go = 0 (skip OCR)
    for body in ("MSP 00001313 shop 80006", "shop 80006", "00001313", "80006"):
        f = _derive("s00b_ticket_facts", {**base, "comments": [{"body": body}]})
        assert f["from_comment"] == 1, body
        c = _derive("s00c_image_candidates", {
            "attachments": _images(2), "can_conclude": 1, "info_ok": 1, "images_ok": 1, "from_comment": f["from_comment"]})
        assert c["go"] == 0, body
    # 2. Only bot comment or text without MSP/shop -> from_comment = 0 -> s00c.go = 1 (run OCR)
    for body in ("Đã bổ sung hình nha", "Dear anh/chị [~baobtg], hiện AMS kiểm tra tồn kho MSP 00006938 tại shop 80938 không còn số lượng bị book (đã đặt = 0)."):
        f = _derive("s00b_ticket_facts", {**base, "comments": [{"body": body}]})
        assert f["from_comment"] == 0, body
        c = _derive("s00c_image_candidates", {
            "attachments": _images(2), "can_conclude": 1, "info_ok": 1, "images_ok": 1, "from_comment": f["from_comment"]})
        assert c["go"] == 1, body



