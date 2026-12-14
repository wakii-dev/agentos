"""#2652 SR-18.1 (VADS; spec ams-sr-18-1 R-2, R-6, R-7, AD-9): the W1 rows that recognise an SR-18.1 ticket, gate its required
data and keep Monitor first. SYNTHETIC paraphrases of the five sample tickets (no names, phones or real codes).

Red when reverted: with the SR-18.1 rows removed from ``ams_required_fields`` the gate asks nothing, and with the VADS rows
removed from ``ams_use_case_keywords`` the five samples are no longer routed to SR-18.1.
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
UC = "SR-18.1"
LP = "LP581840000000000001"  # LP + 18 digits (synthetic)
T1, T2 = "605010120140001", "605010120140002"  # 15 digits (synthetic TCQG)
SO23 = "58088000000000000000123"  # 23 digits starting 58
OA19 = "1720415463132580743"  # 19 digits
IMG = [{"id": "1", "filename": "chung_tu_1.jpg", "mime_type": "image/jpeg"}]


def _pack():
    return json.loads(W1.read_text("utf-8"))


def _rows(name):
    return _pack_table(name, _pack())["rows"]


def _form(shop, mota, so=None, oa=OA19):
    rows = [f"||*Shop*|{shop}|"] if shop else []
    if so:
        rows.append(f"||*SO/Chứng từ*|{so}|")
    rows += [f"||*Mô tả*|{mota}|", "||*Người báo*|tester01|", f"||*OA*|{oa}|"]
    return "\n".join(rows)


SAMPLES = {
    "34844": ("[58271] Kiểm tra thông tin giám hộ không hiện đúng tên khách",
              _form("58271", f"Shop bấm đẩy thông tin của khách lên cổng thành công nhưng thông tin giám hộ không hiện đúng tên khách {T1}")),
    "34855": ("[58075] Đẩy LSTC lên cho khách", _form("58075", f"{LP} - {T1} Nhờ anh chị đẩy LSTC lên cho khách")),
    "34879": (f"[58264] Gỡ mã {T1} trên profile do KH có mã trùng",
              _form("58264", f"{LP} - Tên Khách - {T1}\\\\MTCQG đúng: {T2}\\\\hỗ trợ gỡ mã {T1} trên profile do KH có mã trùng")),
    "34688": (f"[58088] Cập nhật thông tin khách tiêm sang mã {LP}",
              _form("58088", f"cập nhật thông tin khách tiêm vào đơn cọc pre-order sang mã {LP}", so=SO23)),
    "34808": ("[58107] Active lại mã KH và kiểm tra vì sao bị inactive dù đã có mã TCQG và lịch sử tiêm",
              _form("58107", f"{LP} - {T1} Active lại mã KH")),
}
#: synthetic paraphrases of tickets of the neighbouring use cases (SR-14.1 / SR-01.2 / SR-01.1 samples)
REGRESSION = {
    "sr14_reminder": ("CL 1234567 - HỖ TRỢ CHECK LỊCH HẸN TIÊM",
                      f"Dear anh/chị hệ thống\nKH phản ánh không nhận được tin nhắn. Nhờ anh/chị check giúp em có tin nhắn nhắc lịch hẹn tiêm cho KH không ạ\n * Mã LC: {LP}\n * Vaccine: HPV"),
    "sr14_late": ("CL 1234568 - HỖ TRỢ CHECK LỊCH HẸN TIÊM",
                  f"KH đã trễ hẹn tiêm 4 ngày nhưng không nhận được cuộc gọi nhắc lịch. Nhờ anh/chị check giúp em.\n * Mã LC: {LP}\n * Ngày hẹn: 16/10/2026"),
    "sr01_hide": (f"Hỗ trợ ẩn/xóa thông tin do KH {LP} đã mất",
                  f"|h3. +_*Mã shop*_+|58184|\n|h3. +_*Mã KH*_+|{LP} - Tên Khách|\n|h3. +_*Mô tả lỗi (Actual)*_+|Khách này Trung tâm báo đã mất, người nhà muốn ẩn/xoá thông tin trên RSA để không gọi làm phiền nhắc lịch|"),
    "sr01_add_code": (f"Cập nhật mã TCQG {T2} vào profile KH {LP}",
                      f"|h3. +_*Mã shop*_+|58219|\n|h3. +_*Mã KH*_+|{LP} - {T1} - Tên Khách|\n|h3. +_*Mã TCQG đúng*_+|{T2}|\n|h3. +_*Mô tả lỗi (Actual)*_+|Nhờ anh chị gắn mã đúng vào profile, và đẩy mũi tiêm lên cổng để đồng bộ thông tin|"),
    "sr01_remove_code": (f"Cập nhật mã TCQG {T2} vào profile KH {LP}",
                         f"|h3. +_*Mã shop*_+|58121|\n|h3. +_*Mô tả lỗi (Actual)*_+|Nhờ anh chị hỗ trợ gỡ mã TCQG {T1} và gán mã TCQG đúng {T2} vào profile khách hàng do khách khai báo sai thông tin nên TVV tạo dư mã ạ|"),
}


def _check(summary, description, attachments=IMG, rows=None):
    rules = [r for r in (rows if rows is not None else _rows("ams_required_fields")) if r["use_case"] == UC]
    (out,) = required_check([dict(use_case=UC, required=rules, provided={}, description=description, summary=summary, comments=[],
                                  attachments=attachments, agent_comment_times=[])])
    return out


def _missing(out):
    return [r["field"] for r, p in zip(out["rules"], out["present"], strict=True) if p == 0]


def _route(text, rows=None, attachments=None):
    return _score_row(text, _rows("ams_use_case_keywords") if rows is None else rows, project="VADS", attachments=attachments)


# ── required data (sheet Bước 4: ảnh, lý do = từ khoá, mã LCV, mã TCQG, mã shop — đủ cả) ─────────────────────────────────
FIELDS = ["image", "lcv_code", "tcqg_code", "shop_code"]
def _ticket(*, lcv=True, tcqg=True, shop=True, image=True, extra=""):
    parts = ["Gỡ mã TCQG trên profile KH"]
    if lcv:
        parts.append(f"Mã LCV: {LP}")
    if tcqg:
        parts.append(f"Mã TCQG: {T1}")
    summary = "[58075] Gỡ mã TCQG trên profile KH" if shop else "Gỡ mã TCQG trên profile KH"
    return summary, _form("58075" if shop else "", " - ".join(parts) + extra), (IMG if image else [])
def _run(**kw):
    summary, desc, att = _ticket(**kw)
    return _check(summary, desc, attachments=att)
def test_the_sr181_rows_are_four_separate_rows_all_required():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    assert [(r["field"], r["source"], r["tier"]) for r in rows] == [
        ("image", "image_attachment", ""), ("lcv_code", "text", ""), ("tcqg_code", "text", ""), ("shop_code", "text", "")]
    assert all(r["ask"].strip() and re.search(r"[À-ỹ]", r["ask"]) for r in rows)
    assert not [r for r in rows if r["field"] == "customer_code"]  # AD-9 («at least one») is withdrawn
def test_a_ticket_with_the_image_lcv_tcqg_and_shop_passes_the_gate_and_nothing_is_asked():
    out = _run()
    assert out["complete"] == 1 and _missing(out) == [], out["missing_text"]
@pytest.mark.parametrize("absent,field", [("image", "image"), ("lcv", "lcv_code"), ("tcqg", "tcqg_code"), ("shop", "shop_code")])
def test_each_missing_item_is_asked_once_and_alone(absent, field):
    out = _run(**{absent: False})
    assert _missing(out) == [field] and out["complete"] == 0
def test_one_code_alone_is_not_enough_the_alternation_is_gone():
    assert _missing(_run(lcv=False)) == ["lcv_code"]
    assert _missing(_run(tcqg=False)) == ["tcqg_code"]
    assert _missing(_run(lcv=False, tcqg=False)) == ["lcv_code", "tcqg_code"]
def test_shop_code_is_read_from_the_title_prefix_when_the_form_has_no_shop_row():
    summary, desc, att = _ticket(shop=False)
    assert _missing(_check(summary, desc, attachments=att)) == ["shop_code"]
    assert _check("[58075] Gỡ mã TCQG trên profile KH", desc, attachments=att)["complete"] == 1
def test_a_tcqg_pattern_is_silent_inside_the_23_digit_so_and_the_19_digit_oa_and_a_short_lp():
    summary, desc, att = _ticket(tcqg=False)
    with_so = _form("58075", f"Gỡ mã TCQG trên profile KH - Mã LCV: {LP}", so=SO23)
    assert _missing(_check(summary, with_so, attachments=att)) == ["tcqg_code"]
    assert _missing(_check(summary, _form("58075", f"Mã LCV: {LP}", oa=OA19), attachments=att)) == ["tcqg_code"]
    assert _missing(_check(summary, _form("58075", f"Mã LCV: {LP} - {T1}9"), attachments=att)) == ["tcqg_code"]  # 16 digits
    assert _missing(_check(summary, _form("58075", f"mã LP581841 - {T1}"), attachments=att)) == []  # #2824: any digit count is an LCV code
# ── #2730: mã LCV = LP + 7..18 chữ số (RSA VAC CI dùng 7 số, ticket PROD 18 số) ─────────────────────────────────────────
LP7 = "LP5842266"  # LP + 7 digits (synthetic, RSA VAC CI shape)
def _with_lcv(lcv):
    return _check("[58075] Gỡ mã TCQG trên profile KH", _form("58075", f"Gỡ mã TCQG trên profile KH - Mã LCV: {lcv} - Mã TCQG: {T1}"))
def test_a_7_digit_lcv_code_with_tcqg_shop_and_image_passes_the_gate():
    out = _with_lcv(LP7)
    assert out["complete"] == 1 and _missing(out) == [], out["missing_text"]
@pytest.mark.parametrize("lcv", ["LP2048179", "LP5", "LP" + "5" * 18, "LP" + "5" * 25, "LCV675385", "LCV004675385", "lcv1"])
def test_lp_or_lcv_followed_by_any_number_of_digits_is_the_lcv_code(lcv):  # #2824: no digit-count limit (VADS-35232)
    assert _missing(_with_lcv(lcv)) == []
@pytest.mark.parametrize("lcv", ["XLP5842266", "1LP5842266", "XLCV675385", "9LCV675385", "LP", "LCV"])
def test_a_glued_prefix_or_no_digit_is_not_the_lcv_code(lcv):
    assert _missing(_with_lcv(lcv)) == ["lcv_code"]
def test_a_15_digit_tcqg_next_to_a_7_digit_lcv_is_still_read_as_tcqg_only():
    assert _missing(_with_lcv(LP7)) == [] and _missing(_check("[58075] Gỡ mã", _form("58075", f"Mã LCV: {LP7}"))) == ["tcqg_code"]

def test_the_image_ask_names_the_rsa_and_tcqg_screenshot():
    # #2793 (AMS, VADS-35208): the generic «ảnh user gửi kèm yêu cầu» ask is replaced for SR-18.1
    row = next(r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["field"] == "image")
    assert row["ask"] == "hình ảnh mã khách trên RSA và mã TCQG"  # #2922: a noun, the «dear_info» style writes the sentence
    assert _missing(_run(image=False)) == ["image"]


def test_sr181_asks_start_with_dear_reporter():
    # #2922: SR-18.1 uses the «dear_info» ask style ⇒ «Dear anh/chị [~reporter], nhờ anh/chị cung cấp thêm <mục>, <mục> cho …»
    assert {"use_case": UC, "ask_style": "dear_info"} in _rows("ams_ask_styles")
    asks = {r["field"]: r["ask"] for r in _rows("ams_required_fields") if r["use_case"] == UC}
    assert asks == {"image": "hình ảnh mã khách trên RSA và mã TCQG", "lcv_code": "mã LC Vaccine của khách",
                    "tcqg_code": "mã TCQG (15 số) của khách", "shop_code": "mã shop (5 số)"}


def test_the_ask_texts_do_not_match_their_own_pattern_so_asking_never_satisfies_the_gate():
    from services.runtime.text_utils import strip_accents_vi
    for r in (r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["pattern"]):
        folded = strip_accents_vi(r["ask"]).lower()
        assert not re.search(r["pattern"], folded), (r["field"], r["ask"])
        assert len(r["pattern"]) <= 200
def test_red_when_the_sr181_rows_are_removed_nothing_is_gated():
    summary, desc, _ = _ticket()
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] != UC]
    out = _check(summary, desc, attachments=[], rows=rows)
    assert out["has_rules"] == 0 and out["complete"] == 1  # no rows: the missing image is never asked
    assert _check(summary, desc, attachments=[])["complete"] == 0
# ── routing (two sheet keywords + three specific VADS rows) ────────────────────────────────────
SHEET = {"gỡ mã TCQG trên profile KH": "[58264] Gỡ mã TCQG trên profile KH",
         "cập nhật thông tin khách tiêm": "[58088] Cập nhật thông tin khách tiêm"}
VARIANTS = [f"[58264] Gỡ mã {T1} trên profile", "[58264] Nhờ gỡ mã TCQG khỏi profile KH ngay nhé gỡ mã tcqg trên profile",
            "[58088] Cập nhật thông tin người tiêm", "[58088] Cập nhật thông tin khách hàng tiêm"]
def _vads_rows():
    return [r for r in _rows("ams_use_case_keywords") if r["use_case"] == UC and r["project"] == "VADS"]


def test_the_vads_sr181_keyword_rows_are_the_two_sheet_phrases_plus_four_specific_rows():
    vads = _vads_rows()
    # #2583 (keywords 1.40.0): «đẩy … LSTC lên» w3 moved to SR-11.1 (spec OQ-14);
    # generic «cập nhật mũi tiêm» w1 dropped → 5 VADS rows left; «khỏi» row is #2806's LCV-aware form.
    # #3093 (keywords 1.46.0): + «gỡ [mã] LP|LCV<số> [ra] khỏi» (VADS-35423) → 6 rows.
    assert len(vads) == 6 and all(r["weight"] == 3 for r in vads)
    assert sum(1 for r in vads if r["none_of"]) == 1  # only the «active lại» row carries none_of
    shown = [" ".join(r["all_of"]) for r in vads]
    for part in ("trên\\ profile", "cập\\ nhật\\ thông\\ tin", "thông\\ tin\\ giám\\ hộ", "active\\ lại", "khỏi"):
        assert any(part in s for s in shown), part


#: #2767 — synthetic copy of VADS-35168/35170 («Gỡ <TCQG> ra khỏi <LCV>», only «shop» hit SR-17.1 before)
GO_KHOI = (f"[AI TEST] [58005] Gỡ {T1} ra khỏi {LP}",
           f"||*Shop*|58005|\r\n||*Mô tả*|58005 \r\nGỡ {T1} ra khỏi {LP} \r\n"
           "Do hôm khách đi tiêm TTTC không tìm được mã cũ ạ|\r\n||*Người báo*|ABC01|\r\n||*OA*|7467000000000000001|")


#: #2806 — synthetic copy of VADS-35223: the customer code after «khỏi» is «LCV<9 số>», not LP
GO_KHOI_LCV = tuple(s.replace(LP, "LCV000000001") for s in GO_KHOI)


@pytest.mark.parametrize("ticket", [GO_KHOI, GO_KHOI_LCV], ids=["lp", "lcv"])
def test_go_tcqg_ra_khoi_routes_to_sr181_with_a_margin_and_is_red_without_the_row(ticket):
    text = "\n".join(ticket)
    use_case, scores = _route(text)
    assert use_case == UC, scores
    assert scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 2, scores
    assert _route(text, _without_row("khỏi"))[0] != UC
@pytest.mark.parametrize("phrase", sorted(SHEET))
def test_a_sheet_phrase_routes_to_sr181_and_does_not_tie_with_sr011(phrase):
    use_case, scores = _route(SHEET[phrase] + "\n" + _form("58264", "nhờ anh chị hỗ trợ"))
    assert use_case == UC, (phrase, scores)
    # #2583: removed broad rows can leave SR-18.1 as the only scoring UC → default=0
    assert scores[UC] > max((v for k, v in scores.items() if k != UC), default=0), scores
@pytest.mark.parametrize("text", VARIANTS)
def test_small_variations_of_the_sheet_phrases_route_to_sr181(text):
    assert _route(text + "\n" + _form("58264", "nhờ hỗ trợ"))[0] == UC
# #2583: «34855 Đẩy LSTC lên cho khách» moves to SR-11.1 with its row (spec OQ-14) — 4 samples stay.
@pytest.mark.parametrize("name", sorted(set(SAMPLES) - {"34855"}))
def test_all_five_samples_route_to_sr181_with_a_margin(name):
    title, desc = SAMPLES[name]
    use_case, scores = _route(f"{title}\n{desc}", attachments=IMG)  # #2724: an SR-18.1 ticket carries the user's image
    assert use_case == UC, (name, scores)
    assert scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 2, scores


def test_the_lstc_sample_now_routes_to_sr111():
    """#2583: «đẩy LSTC lên» w3 row moved SR-18.1 → SR-11.1 (spec OQ-14) — the sample follows it."""
    title, desc = SAMPLES["34855"]
    use_case, scores = _route(f"{title}\n{desc}")
    assert use_case == "SR-11.1" and UC not in scores, (use_case, scores)


def _without_vads_rows():
    return [r for r in _rows("ams_use_case_keywords") if not (r["use_case"] == UC and r["project"] == "VADS")]
def _without_row(part):
    return [r for r in _rows("ams_use_case_keywords")
            if not (r["use_case"] == UC and r["project"] == "VADS" and part in " ".join(r["all_of"]))]
@pytest.mark.parametrize("name", ["34688", "34879"])
def test_red_when_the_vads_rows_are_removed_the_sheet_samples_leave_sr181(name):
    title, desc = SAMPLES[name]
    assert _route(f"{title}\n{desc}", _without_vads_rows())[0] != UC
# #2583: the «LSTC» row is no longer an SR-18.1 row (moved to SR-11.1) — drop that pair.
@pytest.mark.parametrize("name,part", [("34844", "giám"), ("34808", "active")])
def test_red_when_the_row_is_removed_its_sample_leaves_sr181(name, part):
    title, desc = SAMPLES[name]
    assert _route(f"{title}\n{desc}")[0] == UC
    assert _route(f"{title}\n{desc}", _without_row(part))[0] != UC
    assert _route(f"{title}\n{desc}", _without_vads_rows())[0] != UC
#: synthetic requests that must NOT become SR-18.1 (and keep their own use case)
NEGATIVE = {
    "inactive": ("[58107] Nhờ inactive khách hàng", f"{LP} - {T1} Nhờ inactive khách hàng giúp em, KH đã mất", "SR-01.2"),
    "inactivate_mentions_active": ("[58107] Nhờ inactive khách hàng", f"{LP} - {T1} Nhờ inactive khách hàng, nếu cần thì active lại mã KH sau", "SR-01.2"),
    "history": ("[58107] Kiểm tra lịch sử tiêm của KH", f"{LP} - {T1} Kiểm tra lịch sử tiêm của KH giúp em", "SR-14.1"),
    "push_shot": ("[58107] Lỗi đẩy mũi tiêm lên cổng TCQG", f"{LP} - {T1} Lỗi đẩy mũi tiêm lên cổng TCQG không được", "SR-11.1"),
}
@pytest.mark.parametrize("name", sorted(NEGATIVE))
def test_neighbour_requests_are_not_stolen_by_the_new_rows(name):
    title, desc, expected = NEGATIVE[name]
    use_case, scores = _route(f"{title}\n{_form('58107', desc)}")
    assert use_case == expected and UC not in scores, (name, scores)
@pytest.mark.parametrize("name", sorted(REGRESSION))
def test_tickets_of_the_neighbouring_use_cases_keep_their_routing(name):
    title, desc = REGRESSION[name]
    text = f"{title}\n{desc}"
    assert UC not in _route(text)[1]
    assert _route(text) == _route(text, _without_vads_rows())
def test_other_projects_are_not_touched():
    assert _score_row("[58264] Gỡ mã TCQG trên profile KH\n" + _form("58264", "x"), _rows("ams_use_case_keywords"), project="FADS")[0] != UC
# ── fields / routes ──────────────────────────────────────────────────────────

def test_sr181_is_monitor_first_and_routes_to_its_workflow():
    assert [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC] == [
        {"project": "VADS", "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True, "monitor_ams_required": False}]
    assert [r["workflow_id"] for r in _rows("ams_use_case_routes") if r["use_case"] == UC] == ["wf_ams_sr_18_1"]


def test_versions_follow_the_changed_tables():
    pack = _pack()
    versions = {t["name"]: t["version"] for t in pack["tables"]}
    assert (versions["ams_required_fields"], versions["ams_use_case_keywords"], versions["ams_use_case_fields"]) == ("1.37.0", "1.49.0", "1.59.0")
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.123.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)


def test_w1_01_republishes_above_ci_so_long_chau_binds_our_keywords_table():
    # #2670: a tenant (long_chau) binds ams_use_case_keywords when W1-01 is published as a NEW
    # version. The binding is made at publish time from this pack's table version, there is no
    # static binding in the pack. ci's W1-01 1.93.0 binds keywords 1.31.0 (no SR-18.1 rows), so
    # the SR-18.1 rows load in long_chau only when W1-01 is above 1.93.0 AND the keywords table
    # of this same pack is above 1.31.0.
    pack = _pack()
    auth = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    def _ver(v):
        return tuple(int(x) for x in v.split("."))
    w01 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"]
    kw = next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")
    assert _ver(w01) > _ver("1.93.0"), "W1-01 must be republished above ci 1.93.0 (it bound keywords 1.31.0)"
    assert _ver(kw["version"]) > _ver("1.31.0"), "keywords must be above the 1.31.0 that long_chau binds on ci"
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == w01
    assert any(r["use_case"] == UC and r["project"] == "VADS" for r in kw["rows"])


# ── #2909: the most frequent real title «Gỡ mã TCQG ra khỏi profile (KH) …» (VADS-35260 went to SR-01.1) ──
@pytest.mark.parametrize("title", ["[58236] Gỡ mã TCQG ra khỏi profile khách hàng do TVV tạo dư",
                                   f"[58068] Gỡ mã TCQG ra khỏi profile KH {LP}", f"[58160] Gỡ mã TCQG khỏi profile {LP}"])
def test_go_ma_tcqg_ra_khoi_profile_routes_to_sr181_and_is_red_without_the_row(title):
    text = title + "\n" + _form("58236", f"Khách A - {LP} - {T1} \\\\ nhờ anh chị gỡ mã TCQG ra khỏi profile")
    use_case, scores = _route(text)
    assert use_case == UC and scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 1, scores
    assert _route(text, _without_row("khỏi"))[0] != UC


# ── #2922 (sheet AMS v02 «Kịch bản comment», AMS anh Minh 09/12): the ask follows the sheet; a ticket that only
# «gỡ» a TCQG code asks for the RSA picture only; gộp / xoá / gắn / cập nhật keeps the RSA + TCQG picture ──
_TAIL = " cho yêu cầu này trước khi thực hiện trên hệ thống ạ."
@pytest.mark.parametrize("summary,description,present,items", [
    ("Gỡ mã TCQG ra khỏi profile LCV004675385", "", [0, 1, 1, 1], "hình ảnh mã khách trên RSA"),
    ("Hỗ trợ khách", f"Gỡ {T1} ra khỏi {LP}", [0, 1, 1, 0], "hình ảnh mã khách trên RSA, mã shop (5 số)"),
    ("Gỡ mã TCQG và gộp 2 profile", "", [0, 1, 1, 1], "hình ảnh mã khách trên RSA và mã TCQG"),
    ("Gỡ mã TCQG", "xoá profile trùng", [0, 1, 1, 1], "hình ảnh mã khách trên RSA và mã TCQG"),
    ("Gỡ mã TCQG cũ, gắn mã mới", "", [0, 1, 1, 1], "hình ảnh mã khách trên RSA và mã TCQG"),
    ("Cập nhật mã TCQG vào profile", "", [0, 0, 0, 0],
     "hình ảnh mã khách trên RSA và mã TCQG, mã LC Vaccine của khách, mã TCQG (15 số) của khách, mã shop (5 số)"),
    ("Gỡ mã TCQG ra khỏi profile", "", [1, 0, 1, 1], "mã LC Vaccine của khách"),
])
def test_the_ask_follows_the_sheet_and_what_the_ticket_asks_for(summary, description, present, items):
    from services.tests.test_ams_2465_sr042 import _derive
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    assert [r["field"] for r in rows] == ["image", "lcv_code", "tcqg_code", "shop_code"]
    assert [r["ask_alt_when"] != "" for r in rows] == [True, False, False, False]
    out = _derive(W1.name, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": rows, "present": present, "reasons": ["r"], "missing_hit": 1,
        "styles": _rows("ams_ask_styles"), "use_case": UC, "reporter_name": "31184",
        "mention": "[~31184] ", "key": "VADS-1", "route_note": "", "summary": summary, "description": description})
    assert out["ask_body"] == f"Dear anh/chị [~31184], nhờ anh/chị cung cấp thêm {items}{_TAIL}"
    assert out["ask_reporter"] == ""  # the body already tags the reporter


def test_only_sr181_rows_carry_an_alternative_ask():
    t = next(t for t in _pack()["tables"] if t["name"] == "ams_required_fields")
    assert [c["name"] for c in t["columns"]][-1] == "tier" and {"ask_alt", "ask_alt_when"} <= {c["name"] for c in t["columns"]}
    assert [(r["use_case"], r["field"]) for r in t["rows"] if r["ask_alt"] or r["ask_alt_when"]] == [(UC, "image")]
    assert [r["use_case"] for r in _rows("ams_ask_styles") if r["ask_style"] == "dear_info"] == [UC]


@pytest.mark.parametrize("assignee,greeting", [("AnhBLV1", "Dear anh/chị [~AnhBLV1],"), ("", "Dear anh/chị,")])
def test_the_handoff_comment_tags_the_sm_w1_02_assigns(assignee, greeting):
    from services.tests.test_ams_2465_sr042 import _derive
    team = "Dear anh/chị {assignee}, nhờ anh/chị hỗ trợ cập nhật thông tin khách hàng cho yêu cầu này giúp AMS ạ."
    out = _derive(W1.name, "wf_ams_w1_02", "s04e_comment_text", {
        "team_comment": team, "assignee_placeholder": "{assignee}", "assignee": assignee, "old_body": "", "uc_note": "",
        "nc_text": "", "no_conclusion": "", "existing_comments": []})
    assert out["comment_body"] == greeting + " nhờ anh/chị hỗ trợ cập nhật thông tin khách hàng cho yêu cầu này giúp AMS ạ."
