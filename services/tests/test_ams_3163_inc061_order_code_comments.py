"""#3163 — INC-06.1 đọc mã đơn trong bình luận (TADS-68904, chị Ngân 14/12).

Chị Ngân dựng ca: mô tả thiếu mã đơn, ảnh đủ. Bot hỏi «thiếu mã đơn hàng (23 chữ số)»,
BU bổ sung mã Ở BÌNH LUẬN, bot lại kết luận «ticket và ô nhập chưa có mã đơn Long Châu
23 chữ số ⇒ Bước 8, hỏi lại Requester».

Hai tầng đọc hai nguồn khác nhau nên nói ngược nhau:

* cổng W1 (``ams_ticket_required_check``) gom tiêu đề + mô tả + THÂN BÌNH LUẬN và bắt mã
  bằng ``(?<![0-9])[0-9]{23}(?![0-9])`` ⇒ thấy mã ⇒ ``blocked == 0`` ⇒ BÀN GIAO
  (``s07c_action`` của W1-01 chỉ chạy khi ``blocked == 0``);
* ``s00b_ticket_facts`` của INC-06.1 chỉ gom ô nhập + tiêu đề + mô tả, rồi CẮT TỪ và so
  ``^(\\d{23})$`` ⇒ không thấy mã ⇒ ``n_orders == 0`` ⇒ câu «chưa có mã đơn».

Kèm một lỗi thứ hai của cách cắt từ: Jira xuống dòng ``\\r\\n`` mà danh sách ký tự thay thế
KHÔNG có ``\\r`` ⇒ mã đơn đứng CUỐI DÒNG (kể cả trong Mô tả) dính ``\\r`` và trượt.

2.11.0: gắn khối ``ams_agent_comments`` (#3087 — loại bình luận bot theo SỔ
``tool_invocations``, KHÔNG theo tên tác giả vì bot đăng dưới tên Monitor), nối thân bình
luận của người vào ``raw``, và bắt mã bằng ĐÚNG regex của cổng W1.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
CODE = "80006729301796176606344"
CODE2 = "80006729301796176606300"
SUMMARY = "[AI TEST] Lệch trạng thái giao hàng đơn hàng ↔ nhà vận chuyển (Xanh SM)"
# mô tả thật của TADS-68904: gạch đầu dòng mã đơn bỏ trống, xuống dòng kiểu Jira
DESC_NO_CODE = (
    "Trạng thái giao hàng trên RSA khác nhà vận chuyển, nhờ kiểm tra đơn sau:\r\n - \r\n"
    "Thời gian phát sinh: 08/12/2026"
)
BOT_ASK = {"body": "[~chiennd22] AMS đã tiếp nhận ticket TADS-68904. Để xử lý tiếp, "
                   "nhờ anh/chị bổ sung/làm rõ: thiếu mã đơn hàng (23 chữ số)."}
BU_ADDS = {"body": f"{CODE}\r\nChị bổ sung "}  # nguyên văn bình luận của chị Quyên


def _pack() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == "wf_ams_inc_06_1")


def _facts(wf: dict) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")


def _orders(wf: dict, *, description: str, comments: list, excluded: str = "",
            order_code: str = "", order_codes_in: list | None = None) -> list:
    """Chạy đúng các derivation của s00b_ticket_facts, theo thứ tự khai báo."""
    exprs = {d["as"]: d["expr"] for d in _facts(wf)["params"]["derivations"]}
    col = {"summary": SUMMARY, "description": description, "comments": comments,
           "excluded_indexes": excluded, "order_code": order_code,
           "order_codes_in": order_codes_in, "max_orders": 10}
    for name in ("raw", "desc_codes", "input_code", "human_codes", "desc_superseded",
                 "scanned_codes", "all_codes", "unique_codes", "order_codes"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col["order_codes"]


def test_the_ticket_ngan_filed_now_reads_the_code_the_requester_added_in_a_comment():
    wf = _wf()
    assert _orders(wf, description=DESC_NO_CODE, comments=[BOT_ASK, BU_ADDS]) == [CODE]


def test_a_code_at_the_end_of_a_line_is_read_jira_newlines_are_crlf():
    """Lỗi \\r: cách cắt từ cũ làm mã dính '\\r' và trượt — kể cả trong Mô tả."""
    wf = _wf()
    desc = f"Nhờ kiểm tra đơn sau:\r\n - {CODE}\r\nThời gian phát sinh: 08/12/2026"
    assert _orders(wf, description=desc, comments=[]) == [CODE]


def test_a_code_inside_the_bots_own_comment_is_not_read():
    """Khối ams_agent_comments đánh dấu bình luận bot; chúng không được tính là dữ liệu BU đưa."""
    wf = _wf()
    bot_with_code = [{"body": f"Kết luận: đơn {CODE} đã chuyển team."}]
    assert _orders(wf, description=DESC_NO_CODE, comments=bot_with_code, excluded="0") == []
    # sổ rỗng (guard bỏ qua ib_comment_history) ⇒ mọi bình luận đều đọc
    assert _orders(wf, description=DESC_NO_CODE, comments=bot_with_code) == [CODE]


def test_the_old_ways_of_giving_the_code_still_work():
    wf = _wf()
    desc = f"nhờ kiểm tra đơn sau:\r\n - {CODE} (Xanh SM)\r\nThời gian: 08/12/2026"
    assert _orders(wf, description=desc, comments=[]) == [CODE]                      # mô tả
    assert _orders(wf, description=DESC_NO_CODE, comments=[], order_code=CODE) == [CODE]  # ô nhập
    assert _orders(wf, description=DESC_NO_CODE, comments=[],
                   order_codes_in=[CODE]) == [CODE]                                  # ô nhập nhiều mã


def test_no_code_anywhere_still_asks():
    assert _orders(_wf(), description=DESC_NO_CODE, comments=[BOT_ASK]) == []


def test_several_codes_keep_the_order_they_appear_in_description_first():
    wf = _wf()
    assert _orders(wf, description=f"đơn {CODE2} nhé",
                   comments=[{"body": f"bổ sung thêm {CODE}"}]) == [CODE2, CODE]


def test_a_longer_digit_run_is_not_a_code():
    assert _orders(_wf(), description=f"đơn {CODE}0 nhé", comments=[]) == []


def test_inc_06_1_now_matches_the_w1_gate_exactly():
    """Hai tầng phải dùng CÙNG một regex, nếu không lại lệch như TADS-68904."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    gate = next(r["pattern"] for t in w1["tables"] if t["name"] == "ams_required_fields"
                for r in t["rows"] if r["use_case"] == "INC-06.1" and r["field"] == "order_code")
    exprs = {d["as"]: d["expr"] for d in _facts(_wf())["params"]["derivations"]}
    scanned = exprs["scanned_codes"]            # 2.12.0: chỗ quét tách khỏi all_codes
    assert gate in scanned and gate in exprs["desc_codes"] and gate in exprs["human_codes"]
    assert "^(\\d{23})$" not in scanned  # không còn cắt từ rồi so khớp cứng


def test_the_shared_bot_comment_block_is_wired_in_the_fragment_and_the_pack():
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_06_1.json").read_text("utf-8"))
    assert {b["block"] for b in frag["include_blocks"]} == {"ams_monitor_chosen", "ams_agent_comments"}
    wf = _wf()
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index("s00b_ticket_facts")
    row = _facts(wf)["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    assert wf["version"] == frag["workflow"]["version"] == "2.12.0"
