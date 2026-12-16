"""#2746 SR-01.2 (VADS; spec ams-sr-01-2 R-2, AD-4, AD-7, OQ-10, OQ-11): the W1 rows that recognise an SR-01.2 ticket and
gate its required data. SYNTHETIC tickets only (no real LP codes, names or phones).
Red when reverted: with the SR-01.2 rows removed from ``ams_required_fields`` the gate asks nothing, and with the three
VADS rows removed from ``ams_use_case_keywords`` the sheet phrases no longer route to SR-01.2.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import pytest
from services.tests._ams_required_check import required_check
from services.tests.test_ams_2578_inc12_w1_keywords import _score_row
from services.tests.test_ams_2077_sr223_routing import _table as _pack_table
PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
UC = "SR-01.2"
LP = "LP5842266"  # LP + 7 digits (synthetic, RSA VAC CI shape)
LP18 = "LP581840000000000001"  # LP + 18 digits (synthetic)
PHONE = "0912345678"  # synthetic
IMG = [{"id": "1", "filename": "anh_user.jpg", "mime_type": "image/jpeg"}]
def _pack():
    return json.loads(W1.read_text("utf-8"))
def _rows(name):
    return _pack_table(name, _pack())["rows"]
def _form(body, shop="58184"):
    return f"||*Shop*|{shop}|\n||*Mô tả*|{body}|\n||*Người báo*|tester01|\n||*OA*|1720415463132580743|"
def _check(summary, description, attachments=IMG, rows=None):
    rules = [r for r in (rows if rows is not None else _rows("ams_required_fields")) if r["use_case"] == UC]
    (out,) = required_check([dict(use_case=UC, required=rules, provided={}, description=description, summary=summary, comments=[],
                                  attachments=attachments, agent_comment_times=[])])
    return out
def _missing(out):
    return [r["field"] for r, p in zip(out["rules"], out["present"], strict=True) if p == 0]
def _run(body, image=True, summary="[58184] Vô hiệu hóa profile khách"):
    return _check(summary, _form(body), attachments=IMG if image else [])
def _route(text, rows=None, project="VADS"):
    return _score_row(text, _rows("ams_use_case_keywords") if rows is None else rows, project=project)
# ── required data (sheet: mã profile KH = mã LP HOẶC SĐT, ít nhất một; mô tả lỗi; ảnh) ──────────────────────────────────
def test_the_sr012_rows_are_the_image_and_one_two_branch_customer_code_row():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    assert [(r["field"], r["source"], r["tier"]) for r in rows] == [
        ("customer_code", "text", ""), ("description", "text", "")]
    assert all(r["ask"].strip() and re.search(r"[À-ỹ]", r["ask"]) for r in rows)
    code, desc = rows[0]["pattern"], rows[1]["pattern"]
    assert "|" in code and len(code) <= 200  # ONE row, two branches: «at least one» (SR-18.1 AD-14)
    assert len(desc) <= 200
def test_name_action_and_reason_are_not_required_fields():
    # Only the profile code (LP or phone) and the error description are required; image / name / action / reason are not.
    assert {r["field"] for r in _rows("ams_required_fields") if r["use_case"] == UC}.isdisjoint({"image", "full_name", "name", "action", "reason"})
def test_an_lp_code_and_an_image_pass_the_gate_and_nothing_is_asked():
    out = _run(f"{LP} - Tên Khách - nhờ vô hiệu hóa profile")
    assert out["complete"] == 1 and _missing(out) == [], out["missing_text"]
@pytest.mark.parametrize("lp", [LP, LP18, "lp5842266"])
def test_lp_with_7_to_18_digits_satisfies_the_code_branch(lp):
    assert _missing(_run(f"{lp} nhờ ngừng hoạt động profile")) == []
@pytest.mark.parametrize("phone", [PHONE, "0912 345 678", "+84912345678", "+84 912 345 678", "84912345678", "0100000202", "010 000 0202"])
def test_a_phone_alone_also_passes_the_gate_so_the_workflow_not_w1_asks_for_the_lp_code(phone):
    # Verified behaviour (OQ-10): ONE two-branch row passes when EITHER branch matches. A ticket with only a phone therefore
    # goes through the W1 gate; wf_ams_sr_01_2 (v2.1.0) looks up by phone via vac-person-lookup-by-phone.getVaccinePersonByPhone
    # and resolves a single lcvId or returns need_lp when multiple family profiles share the phone (OQ-8).
    out = _run(f"{phone} - Tên Khách - nhờ vô hiệu hóa profile")
    assert out["complete"] == 1 and _missing(out) == [], (phone, out["missing_text"])
def test_both_an_lp_code_and_a_phone_pass():
    assert _missing(_run(f"{LP} - {PHONE} - Tên Khách")) == []
def test_neither_an_lp_code_nor_a_phone_misses_customer_code_only():
    out = _run("Tên Khách nhờ vô hiệu hóa profile")
    assert _missing(out) == ["customer_code"] and out["complete"] == 0
    assert out["missing_text"].strip()
@pytest.mark.parametrize("noise", [
    "605010120140001",  # 15-digit TCQG code is not a phone
    "58088000000000000000123",  # 23-digit SO / order number
    "1720415463132580743",  # 19-digit OA
    "LP584226",  # LP + 6 digits is too short
    "XLP5842266",  # glued prefix
    "091234567",  # 9 digits
    "09123456789",  # 11 digits
])
def test_numbers_that_are_neither_an_lp_code_nor_a_phone_do_not_count(noise):
    assert _missing(_run(f"{noise} - Tên Khách nhờ vô hiệu hóa profile")) == ["customer_code"]
def test_a_missing_image_is_not_required_and_passes():
    out = _run(f"{LP} - Tên Khách", image=False)
    assert _missing(out) == [] and out["complete"] == 1
def test_missing_code_without_image_asks_customer_code_only():
    assert _missing(_run("Tên Khách", image=False)) == ["customer_code"]
def test_a_ticket_without_name_action_or_reason_is_complete():
    # only the LP code in Mô tả and the image: no full name, no action («vô hiệu hóa»…), no reason (OQ-12: only blocks empty Mô tả)
    out = _check(f"[58184] {LP}", f"||*Shop*|58184|\n||*Mô tả*|{LP}|", attachments=IMG)
    assert out["complete"] == 1 and _missing(out) == []
@pytest.mark.parametrize("summary, desc", [
    ("[58184] Vô hiệu hóa KH", f"|h3. +_*Mã shop*_+|58184|\n|h3. +_*Mã KH*_+|{LP} - Tên Khách|\n|h3. +_*Mô tả lỗi (Actual)*_+|Khách đã mất, người nhà muốn ẩn thông tin|"),
    ("[58184] Vô hiệu hóa KH", f"|h3. _*Mã shop*_|58184|\n|h3. _*Mã KH*_|{LP}|\n|h3. _*Mô tả lỗi*_|Khách trùng hồ sơ|"),
    ("[58032] Vô hiệu hóa KH", f"||*Shop*|58032|\n||*Mô tả*|{LP} - Tên Khách nhờ vô hiệu hóa|\n||*Người báo*|tester01|"),
    ("[58243] Vô hiệu hóa KH", f"||Mã shop|58243|\n||Mã KH|{LP}|\n||Mô tả lỗi (Actual)|Khách yêu cầu khóa profile|"),
    ("[58032] Vô hiệu hóa KH", f"Mã KH: {LP}\nMô tả lỗi: Khách trùng profile"),
    ("[58032] Vô hiệu hóa KH", f"Nhờ anh chị khóa profile {LP} giúp em do tạo trùng."),
])
def test_non_empty_error_description_passes_in_every_vads_form_shape(summary, desc):
    out = _check(summary, desc, attachments=IMG)
    assert out["complete"] == 1 and _missing(out) == [], (summary, desc, out["missing_text"])
@pytest.mark.parametrize("summary, desc", [
    ("[58184] Vô hiệu hóa KH", f"|h3. +_*Mã shop*_+|58184|\n|h3. +_*Mã KH*_+|{LP} - Tên Khách|\n|h3. +_*Mô tả lỗi (Actual)*_+||"),
    ("[58184] Vô hiệu hóa KH", f"|h3. _*Mã shop*_|58184|\n|h3. _*Mã KH*_|{LP}|\n|h3. _*Mô tả lỗi*_||"),
    (f"[58032] Vô hiệu hóa KH {LP}", "||*Shop*|58032|\n||*Mô tả*||\n||*Người báo*|tester01|"),
    (f"[58032] Vô hiệu hóa KH {LP}", "||*Shop*|58032|\n||*Mô tả*|   |\n||*Người báo*|tester01|"),
    ("[58243] Vô hiệu hóa KH", f"||Mã shop|58243|\n||Mã KH|{LP}|\n||Mô tả lỗi (Actual)||"),
    ("[58032] Vô hiệu hóa KH", f"Mã KH: {LP}\nMô tả lỗi:   "),
    (f"[58032] Vô hiệu hóa KH {LP}", ""),
])
def test_empty_error_description_is_flagged_as_missing_in_every_vads_form_shape(summary, desc):
    out = _check(summary, desc, attachments=IMG)
    assert _missing(out) == ["description"] and out["complete"] == 0, (summary, desc, out["missing_text"])
def test_requester_comment_can_supplement_missing_customer_code_or_description():
    rules = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    # 1) Missing customer_code supplemented by a plain human comment
    (c_lp,) = required_check([dict(use_case=UC, required=rules, provided={}, summary="[58032] Vô hiệu hóa KH",
                                   description=_form("Nhờ vô hiệu hóa profile"),
                                   comments=[{"body": LP, "author": "baobtg", "created": "2026-12-09T10:00:00+0700"}],
                                   attachments=[], agent_comment_times=[])])
    assert c_lp["complete"] == 1 and _missing(c_lp) == []
    # 2) Empty Mô tả in h3 form supplemented by a plain human comment (without typing «Mô tả:»)
    h3_empty = f"|h3. +_*Mã shop*_+|58032|\n|h3. +_*Mã KH*_+|{LP}|\n|h3. +_*Mô tả lỗi (Actual)*_+||"
    (c_desc,) = required_check([dict(use_case=UC, required=rules, provided={}, summary="[58032] Vô hiệu hóa KH",
                                     description=h3_empty,
                                     comments=[{"body": "Khách trùng profile nhờ vô hiệu hóa giúp em", "author": "baobtg", "created": "2026-12-09T10:00:00+0700"}],
                                     attachments=[], agent_comment_times=[])])
    assert c_desc["complete"] == 1 and _missing(c_desc) == []
    # 3) A bare LP code comment alone does NOT satisfy empty Mô tả
    (c_bare,) = required_check([dict(use_case=UC, required=rules, provided={}, summary="[58032] Vô hiệu hóa KH",
                                     description=h3_empty,
                                     comments=[{"body": LP, "author": "baobtg", "created": "2026-12-09T10:00:00+0700"}],
                                     attachments=[], agent_comment_times=[])])
    assert c_bare["complete"] == 0 and _missing(c_bare) == ["description"]
def test_the_ask_texts_do_not_match_their_own_pattern_so_asking_never_satisfies_the_gate():
    from services.runtime.text_utils import strip_accents_vi
    for r in (r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["pattern"]):
        assert not re.search(r["pattern"], strip_accents_vi(r["ask"]).lower()), (r["field"], r["ask"])
def test_red_when_the_sr012_rows_are_removed_nothing_is_gated():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] != UC]
    out = _check("[58184] Vô hiệu hóa", _form("Tên Khách"), attachments=[], rows=rows)
    assert out["has_rules"] == 0 and out["complete"] == 1  # no rows: the missing image and code are never asked
    assert _check("[58184] Vô hiệu hóa", _form("Tên Khách"), attachments=[])["complete"] == 0
# ── routing: the four sheet phrases (VADS) ───────────────────────────────────────────────────────────────────────────────
SHEET = {
    "inactive KH": "[58184] Nhờ inactive KH",
    "inactive profile khách hàng": "[58184] Nhờ inactive profile khách hàng",
    "inactive khách hàng trên RSA Vaccine": "[58184] Nhờ inactive khách hàng trên RSA Vaccine",
    "vô hiệu hóa": "[58184] Nhờ vô hiệu hóa profile khách",
    "vô hiệu hoá": "[58184] Nhờ vô hiệu hoá profile khách",
    "ngừng hoạt động": "[58184] Profile của khách ngừng hoạt động",
    "khóa profile": "[58184] Nhờ khóa profile khách",
    "khoá profile": "[58184] Nhờ khoá profile khách",
}
def _vads_rows():
    return [r for r in _rows("ams_use_case_keywords") if r["use_case"] == UC and r["project"] == "VADS"]
def test_the_vads_sr012_keyword_rows_are_the_four_sheet_phrases_with_weight_3():
    vads = _vads_rows()
    assert len(vads) == 4 and all(r["weight"] == 3 for r in vads)
    assert sum(1 for r in vads if r["none_of"]) == 1  # only the «inactive» row carries none_of (bị/đang inactive, active lại)
    assert sorted(len(r["all_of"]) for r in vads) == [1, 2, 2, 2]  # «khóa profile» is narrow alone; the other three need a customer context
    # the two older project-wide rows stay as they were
    assert [r["all_of"] for r in _rows("ams_use_case_keywords") if r["use_case"] == UC and not r["project"]] == [
        ["(?i)inactive\\ khách\\ hàng"], ["(?i)gộp\\ mã\\ KH"]]
@pytest.mark.parametrize("phrase", sorted(SHEET))
def test_a_sheet_phrase_routes_to_sr012_with_a_margin(phrase):
    use_case, scores = _route(SHEET[phrase] + "\n" + _form(f"{LP} - Tên Khách"))
    assert use_case == UC, (phrase, scores)
    assert scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 2, scores
@pytest.mark.parametrize("phrase", sorted(SHEET))
def test_red_when_the_vads_rows_are_removed_the_sheet_phrase_leaves_sr012(phrase):
    rows = [r for r in _rows("ams_use_case_keywords") if r not in _vads_rows()]
    assert _route(SHEET[phrase] + "\n" + _form(f"{LP} - Tên Khách"), rows)[0] != UC
@pytest.mark.parametrize("phrase", sorted(SHEET))
def test_the_sheet_phrases_only_route_in_vads(phrase):
    assert _route(SHEET[phrase] + "\n" + _form("x"), project="FADS")[0] != UC
@pytest.mark.parametrize("text", [
    "[58107] Active lại mã KH và kiểm tra vì sao bị inactive dù đã có mã TCQG",
    "[58107] Active lại mã KH",
])
def test_active_lai_ma_kh_still_routes_to_sr181(text):
    assert _route(text + "\n" + _form(f"{LP} - Tên Khách active lại mã KH", shop="58107"))[0] == "SR-18.1"
@pytest.mark.parametrize("text", [
    "[58107] Active lại mã KH vô hiệu hóa", "[58107] Active lại mã KH vô hiệu hoá",
    "[58107] Active lại mã KH bị khóa profile", "[58107] Active lại mã KH bị khoá profile", "[58107] Active lại mã KH ngừng hoạt động",
])
def test_active_lai_with_a_sheet_phrase_goes_to_sr012_not_to_a_tie_with_sr181(text):
    # SR-18.1 «active lại» row carries none_of for these phrases in BOTH accent spellings; without that the two rows tie 3-3 and
    # the ticket stays unrouted.
    use_case, scores = _route(text + "\n" + _form(f"{LP} - Tên Khách", shop="58107"))
    assert use_case == UC and "SR-18.1" not in scores, scores
def test_hiding_or_deleting_information_of_a_deceased_customer_is_not_routed_to_sr012_yet():
    # OQ-11 (open): the real ticket VADS-33507 («Hỗ trợ ẩn/xóa thông tin do KH … đã mất») has none of the sheet phrases. B chose
    # «bám sheet», so no phrase outside the sheet is added. This pins TODAY'S behaviour; change it only when OQ-11 is answered.
    text = f"Hỗ trợ ẩn/xóa thông tin do KH {LP} đã mất\n" + _form(f"{LP} - Tên Khách đã mất, người nhà muốn ẩn/xoá thông tin trên RSA")
    use_case, scores = _route(text)
    assert use_case != UC and UC not in scores, scores
def test_the_existing_sr012_phrases_still_route():
    for phrase in ("Nhờ inactive khách hàng giúp em", "Nhờ gộp mã KH giúp em"):
        assert _route(phrase + "\n" + _form(LP))[0] == UC, phrase
# ── fields / versions ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_sr012_is_monitor_first_like_sr181_and_keeps_its_route():
    assert [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC] == [
        {"project": "VADS", "use_case": UC, "pl": "", "epic": "", "assignee": "",
         "monitor_only": True, "monitor_ams_required": True, "ack_comment": "", "required_in_use_case": True, "labels": [], "final_assign_manual": False}]
    assert [r["workflow_id"] for r in _rows("ams_use_case_routes") if r["use_case"] == UC] == ["wf_ams_sr_01_2"]
def test_versions_follow_the_changed_tables_in_both_pack_files():
    pack = _pack()
    versions = {t["name"]: t["version"] for t in pack["tables"]}
    assert (versions["ams_required_fields"], versions["ams_use_case_keywords"], versions["ams_use_case_fields"]) == ("1.57.0", "1.51.1", "1.60.1")
    auth = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    w01 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"]
    assert w01 == auth["workflows"]["wf_ams_w1_01"]["version"] == "1.156.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)

@pytest.mark.parametrize("stamp", ["05-08-2025 14:30", "09-12-2025 08:15", "03.12.2025 09:00", "07/08/2025", "2025-05-08 10:00"])
def test_a_date_or_time_is_not_a_phone_so_a_ticket_without_a_customer_code_is_still_asked(stamp):
    assert _missing(_run(f"{stamp} - Tên Khách nhờ vô hiệu hóa profile")) == ["customer_code"]
@pytest.mark.parametrize("phone", ["0901234567", "0901 234 567", "+84 901 234 567", "84901234567", "0901234567."])
def test_written_phone_shapes_still_satisfy_customer_code(phone):
    assert _missing(_run(f"Gọi khách {phone} - Tên Khách")) == []
@pytest.mark.parametrize("code", ["605010120140001", "1720415463132580743", "58184", "58088"])
def test_tcqg_oa_and_shop_codes_do_not_satisfy_customer_code(code):
    assert _missing(_run(f"{code} - Tên Khách nhờ vô hiệu hóa profile")) == ["customer_code"]


# ── review P2: the broad phrases need a customer context (and «inactive» skips passive/reactivation) ─────────────────────
@pytest.mark.parametrize("text", [
    "[58184] Nhờ inactive KH LP5842266",
    "[58184] Nhờ inactive profile khách hàng LP5842266",
    "[58184] Hỗ trợ inactive khách LP5842266 trên RSA Vaccine",
    "[58184] Nhờ vô hiệu hóa profile khách hàng LP5842266",
    "[58184] Khách hàng muốn ngừng hoạt động hồ sơ",
    "[58184] Nhờ khóa profile KH",
])
def test_phrase_with_a_customer_context_still_routes_to_sr012(text):
    assert _route(text)[0] == UC, text


@pytest.mark.parametrize("text", [
    "[58184] Máy in tại shop ngừng hoạt động",
    "[58184] App RSA ngừng hoạt động từ sáng",
    "[58184] Nhờ vô hiệu hóa tài khoản nhân viên",
    "[58184] Vô hiệu hóa voucher đã phát",
    "[58184] Nhờ inactive tài khoản nhân viên",
    "[58184] Inactive voucher đã phát",
    "[58107] Kiểm tra vì sao mã KH LP5842266 bị inactive",
    "[58107] Hồ sơ khách LP5842266 đang inactive nhờ kiểm tra",
])
def test_phrase_without_a_customer_context_does_not_route_to_sr012(text):
    use_case, scores = _route(text)
    assert use_case != UC and UC not in scores, (text, scores)


def test_active_lai_ma_kh_still_routes_to_sr181_after_narrowing():
    assert _route("[58107] Active lại mã KH")[0] == "SR-18.1"

