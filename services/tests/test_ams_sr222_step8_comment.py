"""SR-22.2 — ghi chú Bước 8 theo lời AMS (TADS-69096 ý 1, TADS-69131 ý 2) + mã sửa ở bình luận.

* Ý 1: mã CTKM không tồn tại ⇒ «Dear …, check thấy CTKM <mã> không tồn tại, nhờ anh/chị
  chỉnh sửa & bổ sung Mã CTKM lên Description giúp em nhé.» — có nêu mã như SR-23.2.
* Ý 2: ticket vừa thiếu thông tin vừa sai dữ liệu ⇒ comment từng TÁCH HAI DÒNG (mảnh «mã đơn
  chưa khớp» không có «Dear», rồi mới tới mảnh «Dear …»). Giờ gộp một câu, các mục đánh số.
* Tự rà (TADS-69096, 21h05 → 21h11): chị Quyên đưa mã sai KM-0126-03828374, bốn phút sau nhắn
  «mình chỉnh lại CTKM này nha» kèm KM-0126-038. Máy CỘNG DỒN hai mã, vẫn thấy mã sai không
  tồn tại nên vẫn bảo Requester sửa Description — trong khi họ vừa sửa xong, mà Description
  của ticket đó còn chẳng có mã CTKM nào. Mã nhắn sau phải THAY mã nhắn trước.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
AUTHORING = PACKS / "authoring/fragments/wf_ams_sr_22_2.json"
BAD, GOOD = "KM-0126-03828374", "KM-0126-038"
ASK_AT = "2026-12-16T20:58:38.923+0700"


def _wf() -> dict:
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_22_2")


def _exprs(wf: dict, sid: str) -> dict:
    step = next(s for s in wf["definition"]["steps"] if s["id"] == sid)
    return {d["as"]: d["expr"] for d in step["params"]["derivations"]}


def _note(wf: dict, **col_extra) -> str:
    col = {"reporter_name": "chiennd22", "ticket_unread": 0, "ticket_unread_text": "",
           "order_code": "80006293511794816299577", "code_valid": 1, "missing": [],
           "order_mismatch": 0, "summary_order_codes": [], "desc_order_codes": [],
           "check_id": "conditions_met", "asked_unknown_text": ""}
    col.update(col_extra)
    return evaluate(_exprs(wf, "s03d_ticket_text")["monitor_note"], {"col": col})


# ── ý 1 (TADS-69096): lời AMS cho mã CTKM không tồn tại ────────────────────────
def test_a_promotion_code_that_does_not_exist_is_asked_about_in_the_words_ams_uses():
    wf = _wf()
    note = _note(wf, check_id="promo_code_not_found", asked_unknown_text=BAD)
    assert note == ("Dear [~chiennd22], check thấy CTKM KM-0126-03828374 không tồn tại, "
                    "nhờ anh/ chị chỉnh sửa & bổ sung Mã CTKM lên Description giúp em nhé.")


def test_several_unknown_codes_are_all_named():
    wf = _wf()
    note = _note(wf, check_id="promo_code_not_found", asked_unknown_text=f"{BAD}, KM-9999-999")
    assert BAD in note and "KM-9999-999" in note


# ── ý 2 (TADS-69131): một loại lỗi giữ câu cũ, từ hai loại mới đánh số ─────────
# Khuôn do AMS chốt 17/12 và SR-23.2 1.13.0 (#3376) đã dựng — SR-22.2 phải trùng từng chữ.
def test_a_single_problem_keeps_the_sentence_that_was_already_approved():
    """Ngưỡng là SỐ MỤC (SR-23.2 1.13.1): một mục ⇒ câu cũ, không đánh số."""
    wf = _wf()
    note = _note(wf, check_id="info_incomplete", missing=["CTKM"])
    assert "1)" not in note
    assert note == ("Dear [~chiennd22], chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm "
                    "thông tin CTKM.")


def test_two_missing_fields_already_make_a_numbered_list():
    """Hai mục cùng loại «Thiếu thông tin …» vẫn đánh số — AMS đổi ý 18/12 (FADS-54301)."""
    wf = _wf()
    note = _note(wf, check_id="info_incomplete", missing=["CTKM", "thời gian áp dụng"])
    assert note.split(":\n", 1)[1].split("\n") == [
        "1) Thiếu thông tin CTKM", "2) Thiếu thông tin thời gian áp dụng"]


def test_two_kinds_of_problem_become_one_numbered_comment():
    """Đỏ khi quay lại: mảnh «mã đơn chưa khớp» từng đứng riêng một dòng, không có «Dear»."""
    wf = _wf()
    note = _note(wf, order_mismatch=1, code_valid=0, missing=["CTKM"],
                 summary_order_codes=["80006293511794816299577"],
                 desc_order_codes=["80006293511794816299576"],
                 check_id="promo_code_not_found", asked_unknown_text=BAD)
    assert note.count("Dear ") == 1
    head, body = note.split(":\n", 1)
    assert head == ("Dear [~chiennd22], chưa đủ cơ sở để kiểm tra nhờ anh/ chị check lại và "
                    "chỉnh sửa/ bổ sung lên Description các thông tin như sau")
    assert body.split("\n") == [
        "1) Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006293511794816299577) "
        "và Description (80006293511794816299576)",
        "2) Chương trình khuyến mãi KM-0126-03828374 không tồn tại",
        "3) Thiếu thông tin CTKM"]


def test_the_wording_is_the_same_as_the_sister_use_case():
    """SR-22.2 và SR-23.2 cùng một khuôn comment — lệch chữ là requester thấy ngay."""
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    sr232 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_23_2")
    theirs = next(d["expr"] for s in sr232["definition"]["steps"] if s["id"] == "s03d_ticket_text"
                  for d in s["params"]["derivations"] if d["as"] == "handoff_reply_text")
    ours = _exprs(_wf(), "s03d_ticket_text")["monitor_note"]
    phrase = ("chưa đủ cơ sở để kiểm tra nhờ anh/ chị check lại và chỉnh sửa/ bổ sung lên "
              "Description các thông tin như sau:")
    assert phrase in theirs and phrase in ours


def test_an_order_that_does_not_exist_keeps_its_own_sentence():
    wf = _wf()
    assert _note(wf, check_id="order_not_found") == (
        "Dear [~chiennd22], check thấy đơn hàng 80006293511794816299577 không tồn tại, "
        "nhờ anh/chị check lại giúp em.")


def test_a_ticket_that_could_not_be_read_still_says_so_first():
    wf = _wf()
    assert _note(wf, ticket_unread=1, ticket_unread_text="403", missing=["CTKM"]) == \
        "Chưa đọc được ticket (403)."


def test_a_ticket_with_nothing_wrong_writes_no_step_8_note():
    assert _note(_wf()) == ""


def test_a_reporter_without_a_jira_handle_is_addressed_politely():
    wf = _wf()
    assert _note(wf, reporter_name="Lê Thúy Quyên", missing=["CTKM"]).startswith("Dear anh/chị, ")


# ── mã sửa ở bình luận ──────────────────────────────────────────────────────────
def _superseded(wf: dict, comments: list, asked: list) -> list:
    exprs = _exprs(wf, "s00b_ticket_facts")
    col = {"comments": comments, "asked_codes": asked, "ask_at": ASK_AT, "ask_by": "AMS"}
    for name in ("promo_last_codes", "promo_superseded"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col["promo_superseded"]


def _live(wf: dict, asked_rows: list, promos: list, superseded: list) -> list:
    col = {"asked_rows": asked_rows, "promos": promos, "superseded": superseded}
    return evaluate(_exprs(wf, "s02d_promo_conditions")["asked_live"], {"col": col})


def _comment(body: str, created: str, who: str = "Lê Thúy Quyên") -> dict:
    return {"body": body, "created": created, "author_name": who}


def test_the_code_the_requester_sent_later_replaces_the_one_sent_before():
    """TADS-69096 nguyên văn: 21h05 mã sai, 21h11 «mình chỉnh lại CTKM này nha»."""
    wf = _wf()
    comments = [_comment(BAD, "2026-12-16T21:05:42.191+0700"),
                _comment(f"{GOOD}\r\nMình chỉnh lại CTKM này nha ", "2026-12-16T21:11:35.715+0700")]
    assert _superseded(wf, comments, [BAD, GOOD]) == [BAD]


def test_comments_out_of_order_are_still_read_by_time_not_by_position():
    wf = _wf()
    comments = [_comment(GOOD, "2026-12-16T21:11:35.715+0700"),
                _comment(BAD, "2026-12-16T21:05:42.191+0700")]
    assert _superseded(wf, comments, [BAD, GOOD]) == [BAD]


def test_a_replaced_code_is_only_dropped_when_promotion_says_it_does_not_exist():
    """Không đoán: mã bị thay mà CÓ THẬT thì vẫn kiểm."""
    wf = _wf()
    rows = [{"code": BAD, "state": "missing_final"}, {"code": GOOD, "state": "on_order"}]
    unknown = [{"code": BAD, "found": 0, "failed": 0}, {"code": GOOD, "found": 1, "failed": 0}]
    real = [{"code": BAD, "found": 1, "failed": 0}, {"code": GOOD, "found": 1, "failed": 0}]
    assert _live(wf, rows, unknown, [BAD]) == [GOOD]
    assert _live(wf, rows, real, [BAD]) == [BAD, GOOD]


def test_a_code_promotion_could_not_be_read_is_never_dropped_silently():
    wf = _wf()
    rows = [{"code": BAD, "state": "missing_final"}]
    failed = [{"code": BAD, "found": 0, "failed": 1}]
    assert _live(wf, rows, failed, [BAD]) == [BAD]


def test_nothing_is_dropped_when_the_requester_never_answered():
    wf = _wf()
    assert _superseded(wf, [], [BAD]) == []
    assert _superseded(wf, [_comment("không có mã nào", "2026-12-16T21:05:00.000+0700")], [BAD]) == []


def test_a_comment_by_the_bot_itself_never_replaces_the_requesters_code():
    """Bot nhắc lại mã trong kết luận; đó không phải lời Requester."""
    wf = _wf()
    comments = [_comment(BAD, "2026-12-16T21:05:42.191+0700"),
                _comment(f"CTKM cần kiểm tra (Requester nêu): {GOOD}",
                         "2026-12-16T21:12:43.192+0700", who="AMS")]
    assert _superseded(wf, comments, [BAD]) == []


def test_a_comment_before_the_bot_asked_does_not_count_as_an_answer():
    wf = _wf()
    comments = [_comment(GOOD, "2026-12-16T20:00:00.000+0700")]
    assert _superseded(wf, comments, [BAD, GOOD]) == []


def test_the_conclusion_and_the_sentence_both_read_the_live_list():
    wf = _wf()
    e = _exprs(wf, "s02d_promo_conditions")
    assert "col['asked_live']" in e["asked_unknown_count"]
    assert "col['asked_live']" in e["asked_summary"]


def test_the_authoring_fragment_and_the_finished_pack_agree():
    frag = json.loads(AUTHORING.read_text("utf-8"))
    assert frag["workflow"]["version"] == _wf()["version"] == "1.9.1"
    assert frag["workflow"]["definition"]["steps"] == _wf()["definition"]["steps"]
