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


# ── ý 1 ─────────────────────────────────────────────────────────────────────────
def test_a_promotion_code_that_does_not_exist_is_asked_about_in_the_words_ams_uses():
    wf = _wf()
    note = _note(wf, check_id="promo_code_not_found", asked_unknown_text=BAD)
    assert note == ("Dear [~chiennd22], check thấy CTKM KM-0126-03828374 không tồn tại, "
                    "nhờ anh/chị chỉnh sửa & bổ sung Mã CTKM lên Description giúp em nhé.")


def test_the_code_is_named_so_the_requester_knows_which_one_to_fix():
    """SR-23.2 nêu mã từ lâu; SR-22.2 trước đây cũng nêu — không được rơi mất."""
    wf = _wf()
    assert BAD in _note(wf, check_id="promo_code_not_found", asked_unknown_text=BAD)


def test_several_unknown_codes_are_all_named():
    wf = _wf()
    note = _note(wf, check_id="promo_code_not_found", asked_unknown_text=f"{BAD}, KM-9999-999")
    assert BAD in note and "KM-9999-999" in note


# ── ý 2 ─────────────────────────────────────────────────────────────────────────
def test_a_ticket_that_is_both_incomplete_and_wrong_gets_one_comment_not_two_lines():
    """Đỏ khi quay lại: trước đây mảnh «mã đơn chưa khớp» đứng riêng, không có «Dear»."""
    wf = _wf()
    note = _note(wf, order_mismatch=1, code_valid=0, missing=["CTKM"],
                 summary_order_codes=["80006293511794816299577"],
                 desc_order_codes=["80006293511794816299576"],
                 check_id="promo_code_not_found", asked_unknown_text=BAD)
    assert note.count("Dear ") == 1
    assert note.startswith("Dear [~chiennd22], chưa đủ cơ sở để kiểm tra nhờ anh/chị check lại "
                           "và chỉnh sửa/bổ sung lên Description các thông tin như sau:\n")
    body = note.split(":\n", 1)[1].split("\n")
    assert body[0] == ("1) Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006293511794816299577) "
                       "và Description (80006293511794816299576)")
    assert body[1] == "2) Thiếu thông tin CTKM"
    assert body[2] == "3) Chương trình khuyến mãi KM-0126-03828374 không tồn tại"


def test_the_items_are_numbered_in_order_and_none_is_dropped():
    wf = _wf()
    note = _note(wf, code_valid=0, missing=["CTKM", "thời gian áp dụng"])
    lines = note.split(":\n", 1)[1].split("\n")
    assert [l[:3] for l in lines] == ["1) ", "2) ", "3) "]
    assert len(lines) == 3


def test_a_single_problem_is_written_as_a_sentence_not_as_a_one_item_list():
    wf = _wf()
    note = _note(wf, missing=["CTKM"])
    assert "1)" not in note
    assert note == ("Dear [~chiennd22], chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và "
                    "chỉnh sửa/bổ sung lên Description: Thiếu thông tin CTKM.")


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
    assert frag["workflow"]["version"] == _wf()["version"] == "1.7.0"
    assert frag["workflow"]["definition"]["steps"] == _wf()["definition"]["steps"]
