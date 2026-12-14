"""#3164 (INC-07.1) + #3165 (INC-19.1) — lặp đúng hai lỗi của #3163 (INC-06.1, TADS-68904).

1. **Mù bình luận.** ``s00b_ticket_facts`` chỉ gom ô nhập + tiêu đề + mô tả ⇒ BU bổ sung mã đơn
   ở bình luận thì không bao giờ đọc được. Trong khi cổng W1 (``ams_ticket_required_check``) CÓ
   đọc bình luận ⇒ cổng thấy đủ ⇒ ``blocked == 0`` ⇒ bàn giao ⇒ use case lại thấy ``n_orders == 0``:
   hai tầng nói ngược nhau, ticket kẹt.
   INC-19.1 nối dây nửa vời — có nhận ``comments`` nhưng chỉ để tính ``ask_at`` /
   ``first_check_date``, ``raw`` không nối vào.
2. **Lỗi ``\\r``.** Jira xuống dòng ``\\r\\n`` mà danh sách 19 ký tự thay thế của cách cắt từ KHÔNG
   có ``\\r`` ⇒ mã đơn đứng CUỐI DÒNG — kể cả trong Mô tả — dính ``\\r`` và trượt ``^(\\d{23})$``.

Sửa như #3163: gắn khối ``ams_agent_comments`` (#3087 — loại bình luận bot theo SỔ
``tool_invocations``, KHÔNG theo tên tác giả vì bot đăng dưới tên Monitor), ``raw`` nối thân bình
luận của người, ``all_codes`` dùng ĐÚNG regex của cổng W1.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
CODE = "80006729301796176606344"
CODE2 = "80006729301796176606300"
DESC_NO_CODE = "Nhờ kiểm tra đơn sau:\r\n - \r\nThời gian phát sinh: 08/12/2026"
BOT_ASK = {"body": "AMS đã tiếp nhận ticket. Nhờ anh/chị bổ sung: thiếu mã đơn hàng (23 chữ số)."}
BU_ADDS = {"body": f"{CODE}\r\nChị bổ sung "}
WFS = ["wf_ams_inc_07_1", "wf_ams_inc_19_1"]


def _pack() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def _wf(wf_id: str, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _facts(wf: dict) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")


def _orders(wf_id: str, *, description: str, comments: list, excluded: str = "",
            order_code: str = "", order_codes_in: list | None = None) -> list:
    exprs = {d["as"]: d["expr"] for d in _facts(_wf(wf_id))["params"]["derivations"]}
    col = {"summary": "Ticket mẫu", "description": description, "comments": comments,
           "excluded_indexes": excluded, "order_code": order_code,
           "order_codes_in": order_codes_in, "max_orders": 10}
    for name in ("raw", "all_codes", "unique_codes", "order_codes"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col["order_codes"]


@pytest.mark.parametrize("wf_id", WFS)
def test_a_code_the_requester_adds_in_a_comment_is_read(wf_id):
    assert _orders(wf_id, description=DESC_NO_CODE, comments=[BOT_ASK, BU_ADDS]) == [CODE]


@pytest.mark.parametrize("wf_id", WFS)
def test_a_code_at_the_end_of_a_line_is_read_jira_newlines_are_crlf(wf_id):
    desc = f"Nhờ kiểm tra đơn sau:\r\n - {CODE}\r\nThời gian phát sinh: 08/12/2026"
    assert _orders(wf_id, description=desc, comments=[]) == [CODE]


@pytest.mark.parametrize("wf_id", WFS)
def test_a_code_inside_the_bots_own_comment_is_not_read(wf_id):
    bot = [{"body": f"Kết luận: đơn {CODE} đã chuyển team."}]
    assert _orders(wf_id, description=DESC_NO_CODE, comments=bot, excluded="0") == []
    # sổ rỗng (guard bỏ qua ib_comment_history) ⇒ mọi bình luận đều đọc
    assert _orders(wf_id, description=DESC_NO_CODE, comments=bot) == [CODE]


@pytest.mark.parametrize("wf_id", WFS)
def test_the_old_ways_of_giving_the_code_still_work(wf_id):
    desc = f"nhờ kiểm tra đơn sau:\r\n - {CODE} (Xanh SM)\r\nThời gian: 08/12/2026"
    assert _orders(wf_id, description=desc, comments=[]) == [CODE]
    assert _orders(wf_id, description=DESC_NO_CODE, comments=[], order_code=CODE) == [CODE]
    assert _orders(wf_id, description=DESC_NO_CODE, comments=[], order_codes_in=[CODE]) == [CODE]


@pytest.mark.parametrize("wf_id", WFS)
def test_no_code_anywhere_still_asks(wf_id):
    assert _orders(wf_id, description=DESC_NO_CODE, comments=[BOT_ASK]) == []


@pytest.mark.parametrize("wf_id", WFS)
def test_several_codes_keep_the_order_they_appear_in_description_first(wf_id):
    assert _orders(wf_id, description=f"đơn {CODE2} nhé",
                   comments=[{"body": f"bổ sung thêm {CODE}"}]) == [CODE2, CODE]


@pytest.mark.parametrize("wf_id", WFS)
def test_a_longer_digit_run_is_not_a_code(wf_id):
    assert _orders(wf_id, description=f"đơn {CODE}0 nhé", comments=[]) == []


@pytest.mark.parametrize("wf_id", WFS)
def test_the_use_case_now_matches_the_w1_gate_exactly(wf_id):
    """Hai tầng phải dùng CÙNG một regex, nếu không lại lệch như TADS-68904."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    patterns = {r["pattern"] for t in w1["tables"] if t["name"] == "ams_required_fields"
                for r in t["rows"] if r["field"] == "order_code" and r["pattern"]}
    all_codes = next(d["expr"] for d in _facts(_wf(wf_id))["params"]["derivations"] if d["as"] == "all_codes")
    assert any(p in all_codes for p in patterns)
    assert "^(\\d{23})$" not in all_codes  # không còn cắt từ rồi so khớp cứng


@pytest.mark.parametrize("wf_id", WFS)
def test_the_shared_bot_comment_block_is_wired(wf_id):
    wf = _wf(wf_id)
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index("s00b_ticket_facts")
    row = _facts(wf)["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    assert "ib_comment_history" in _facts(wf)["depends_on"]


def test_the_block_is_declared_where_each_workflow_is_authored():
    overlay = json.loads((PACKS / "authoring/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    inc07 = overlay["workflows"]["wf_ams_inc_07_1"]
    assert [b["block"] for b in inc07["include_blocks"]] == ["ams_agent_comments"]
    assert inc07["version"] == _wf("wf_ams_inc_07_1")["version"] == "2.2.0"

    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_19_1.json").read_text("utf-8"))
    assert "ams_agent_comments" in [b["block"] for b in frag["include_blocks"]]
    assert frag["workflow"]["version"] == _wf("wf_ams_inc_19_1")["version"] == "2.14.0"


def test_inc_19_1_still_reads_comments_for_its_own_timings():
    """ask_at / first_check_date vẫn đọc comments (chưa đổi — tách ở #3165)."""
    exprs = {d["as"]: d["expr"] for d in _facts(_wf("wf_ams_inc_19_1"))["params"]["derivations"]}
    for name in ("ask_at", "first_check_date"):
        assert "col['comments']" in exprs[name] or "map_value('comments'" in exprs[name]
