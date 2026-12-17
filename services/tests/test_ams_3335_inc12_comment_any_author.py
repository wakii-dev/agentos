"""#3335 — INC-12.1 (gồm nhánh INC-12.3) + INC-12.2 nhận mã từ bình luận của MỌI người trừ bot.

Chủ chốt 17/12 (chuẩn #3087; thiết kế docs/ams-review/comment-source-audit-1712.md §2.2): trước đây
``s00b_ticket_facts`` chỉ quét tiêu đề + mô tả, nên mã đơn / mã giao dịch người báo bổ sung ở bình
luận không bao giờ được đọc. Nay gắn khối ``ams_agent_comments`` (loại bình luận BOT theo SỔ
``tool_invocations``, không theo tên tác giả vì bot đăng dưới tên Monitor), nối thân bình luận người
vào chuỗi quét bằng ĐÚNG regex mã của UC.

Offline, no DB: chạy chính các derivation đã ship trong pack bằng ``expr_engine``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK = "ams-w3-finance-reconciliation"

SO1, SO2 = "12345A1B2C3D4E5F6G7H8I9", "67890Z9Y8X7W6V5U4T3S2R1"      # INC-12.1: 5 số shop + 17–27
GD1, GD2 = "1234500112233445566778899", "6789000998877665544332211"   # INC-12.2: 5 số shop + 20–35
ONLINE = "30298A1B2C3D4E5F6G7H8I9"                                    # INC-12.3: shop online
DESC = "Nhờ kiểm tra giao dịch thẻ nạp, NCC chưa trả kết quả."

#: mỗi UC: (wf, mã mẫu 1, mã mẫu 2, các derivation cần để ra count/code)
UCS = {
    "wf_ams_inc_12_1": (SO1, SO2),
    "wf_ams_inc_12_2": (GD1, GD2),
}
_NEED = {
    "wf_ams_inc_12_1": ["max_text_chars", "online_shop", "shop_pattern", "so_pattern", "skip_pattern",
                        "ticket_error", "ticket_read", "text_too_long", "comment_bodies", "comment_kept", "comment_scan",
                        "desc_codes", "comment_codes_all", "comment_codes", "ticket_codes", "typed",
                        "codes", "count", "code", "ticket_shop", "shop_source", "shop", "branch"],
    "wf_ams_inc_12_2": ["max_text_chars", "max_codes", "code_pattern", "find_pattern", "ticket_error",
                        "ticket_read", "text_too_long", "comment_bodies", "comment_kept", "comment_scan", "ticket_found",
                        "ticket_codes", "typed_raw", "typed_given", "typed_ok", "codes_src", "codes_all",
                        "codes", "count"],
}


def _pack() -> dict:
    return json.loads((PACKS / f"{PACK}.json").read_text("utf-8"))


def _overlay() -> dict:
    return json.loads((PACKS / f"authoring/{PACK}.json").read_text("utf-8"))


def _wf(wf_id: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _facts(wf_id: str) -> dict:
    return next(s for s in _wf(wf_id)["definition"]["steps"] if s["id"] == "s00b_ticket_facts")


def _run(wf_id: str, *, description: str = DESC, summary: str = "Giao dịch pending",
         comments: list | None = None, excluded: str = "", typed: str = "") -> dict:
    ders = {d["as"]: d["expr"] for d in _facts(wf_id)["params"]["derivations"]}
    col = {"summary": summary, "description": description, "comments": comments or [],
           "excluded_indexes": excluded, "typed_code": typed, "error": None, "typed_shop": "",
           "shop_code": ""}
    for name in _NEED[wf_id]:
        col[name] = evaluate(ders[name], {"col": col})
    return col


def _c(body: str) -> dict:
    return {"body": body, "author": "Nguoi Khac"}


@pytest.fixture(params=sorted(UCS))
def uc(request):
    return request.param, *UCS[request.param]


def test_a_code_a_person_other_than_the_reporter_adds_in_a_comment_is_read(uc):
    wf, c1, _ = uc
    col = _run(wf, comments=[_c(f"Bổ sung mã: {c1}")])
    assert (col["count"], col["codes"]) == (1, [c1])


def test_a_code_inside_a_bot_comment_is_not_read(uc):
    """Bảng kết quả của UC hay nhắc mã ⇒ phải loại theo SỔ (excluded_indexes), không theo tên."""
    wf, c1, _ = uc
    bot = {"body": f"Kết quả: giao dịch {c1} đang xử lý", "author": "Monitor"}
    assert _run(wf, comments=[bot], excluded="0")["count"] == 0
    # chỉ số loại đúng bình luận bot, bình luận người ở chỉ số khác vẫn đọc
    col = _run(wf, comments=[bot, _c(f"mã đúng là {c1}")], excluded="0")
    assert col["codes"] == [c1]


def test_the_description_is_read_first_and_the_comment_adds_after(uc):
    wf, c1, c2 = uc
    col = _run(wf, description=f"Mã {c1} chưa xong", comments=[_c(f"thêm {c2}")])
    assert col["codes"][:1] == [c1]
    assert c2 in col["codes"]


def test_two_different_codes_still_ask_in_12_1_and_stay_listed_in_12_2():
    """12.1: ticket phải có đúng một mã ⇒ hai mã khác nhau hỏi lại như cũ."""
    col = _run("wf_ams_inc_12_1", description=f"Mã {SO1}", comments=[_c(f"đính chính {SO2}")])
    assert col["count"] == 2 and col["code"] == ""
    col2 = _run("wf_ams_inc_12_2", description=f"Mã {GD1}", comments=[_c(f"đính chính {GD2}")])
    assert col2["count"] == 2   # 12.2 nhận tối đa 5 mã, vẫn tra từng mã như khi mô tả có 2 mã


def test_a_comment_repeating_the_description_code_is_not_a_second_code(uc):
    wf, c1, _ = uc
    col = _run(wf, description=f"Mã {c1}", comments=[_c(f"em xác nhận lại mã {c1}")])
    assert (col["count"], col["codes"]) == (1, [c1])


def test_the_typed_code_still_wins_over_a_comment(uc):
    wf, c1, c2 = uc
    col = _run(wf, typed=c1, comments=[_c(f"mã khác {c2}")])
    assert col["codes"] == [c1]


def test_a_long_description_does_not_blank_the_comment_part(uc):
    """text_too_long vẫn chỉ tính tiêu đề + mô tả; bình luận có ngưỡng riêng, không bị rỗng theo."""
    wf, c1, _ = uc
    col = _run(wf, description="x" * 10050, comments=[_c(f"mã đây {c1}")])
    assert col["text_too_long"] == 1 and col["codes"] == [c1]


def test_a_very_long_comment_is_cut_not_dropped(uc):
    wf, c1, _ = uc
    col = _run(wf, comments=[_c(f"{c1} " + "y" * 20000)])
    assert col["codes"] == [c1] and len(col["comment_scan"]) <= 10000


def test_an_old_long_comment_does_not_hide_the_newest_comment(uc):
    """#3336-style: giữ bình luận MỚI NHẤT trong giới hạn, không giữ 10.000 ký tự ĐẦU."""
    wf, c1, _ = uc
    old = [_c("z" * 9000), _c("w" * 9000)]
    col = _run(wf, comments=old + [_c(f"mã mới nhất {c1}")])
    assert col["codes"] == [c1]


LONG = {"wf_ams_inc_12_1": "12345" + "A1B2C3D4E5" * 2 + "F6G7H8I", "wf_ams_inc_12_2": "12345" + "A1B2C3D4E5" * 3 + "F6G7H"}


def test_a_code_is_never_cut_in_half_at_the_limit(uc):
    """Mã dài nhất của UC đứng ở bình luận mới; bình luận cũ gần đầy: cắt cứng 10.000 ký tự ĐẦU sẽ chặt
    đuôi mã (vẫn khớp regex ⇒ mã SAI). Cắt ở ranh giới bình luận thì mã còn nguyên."""
    wf, _, _ = uc
    code = LONG[wf]
    col = _run(wf, comments=[_c("a " * 4985), _c(code)])
    assert col["codes"] == [code]


def test_no_code_anywhere_still_asks(uc):
    wf, _, _ = uc
    assert _run(wf, comments=[_c("em đã gửi ảnh rồi ạ")])["count"] == 0


def test_inc_12_3_branch_is_taken_from_a_comment_code():
    col = _run("wf_ams_inc_12_1", comments=[_c(f"đơn online {ONLINE}")])
    assert col["codes"] == [ONLINE] and col["branch"] == "INC-12.3"


@pytest.mark.parametrize("wf_id", sorted(UCS))
def test_the_shared_bot_comment_block_is_wired_in_the_pack(wf_id):
    wf = _wf(wf_id)
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index("s00b_ticket_facts")
    facts = _facts(wf_id)
    row = facts["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    assert "ib_comment_history" in facts["depends_on"]


@pytest.mark.parametrize("wf_id,version", [("wf_ams_inc_12_1", "2.9.1"), ("wf_ams_inc_12_2", "1.9.1")])
def test_overlay_and_pack_agree_on_block_and_version(wf_id, version):
    ov = _overlay()["workflows"][wf_id]
    assert [b["block"] for b in ov["include_blocks"]] == ["ams_ticket_fields", "ams_agent_comments"]
    assert ov["include_blocks"][1]["before"] == "s00b_ticket_facts"
    assert ov["version"] == _wf(wf_id)["version"] == version
    assert {d["as"]: d["expr"] for d in ov["steps"]["s00b_ticket_facts"]["params"]["derivations"]} == \
        {d["as"]: d["expr"] for d in _facts(wf_id)["params"]["derivations"]}


@pytest.mark.parametrize("name", ["wf_ams_inc_12_1", "wf_ams_inc_12_1_broken",
                                  "wf_ams_inc_12_2", "wf_ams_inc_12_2_broken"])
def test_goldens_load_the_ledger_double(name):
    first = json.loads((GOLDEN / f"{name}.jsonl").read_text("utf-8").split("\n")[0])
    assert "agentos-tool-invocations" in first["golden_config"]["mock_servers"]
