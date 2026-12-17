"""#3336 (SR-12.1) — mã PO / Id POMRP bổ sung ở bình luận của mọi người trừ bot (chuẩn #3087).

``s00b_ticket_facts`` của ``wf_ams_sr_12_1`` chỉ quét tiêu đề + mô tả ⇒ BU bổ sung mã PO ở
bình luận thì không bao giờ đọc được. Sửa như #3163/#3164/#3165: gắn khối ``ams_agent_comments``
(loại bình luận bot theo SỔ ``tool_invocations``, KHÔNG theo tên tác giả — bot đăng dưới tên
Monitor), bước cổng nối thân bình luận của người vào chuỗi quét bằng ĐÚNG ``po_pattern`` /
``pomrp_pattern`` cũ. Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
WF = "wf_ams_sr_12_1"
PO = "PO202401010001_1"
PO2 = "PO202401010002_1"
DESC_NO_CODE = "NCC báo không thấy PO trên cổng.\r\nNhờ AMS kiểm tra giúp."
BOT = {"body": f"AMS đã tra: {PO2} đang chờ NCC xác nhận."}
HUMAN = {"body": f"Chị bổ sung mã PO: {PO}\r\nCảm ơn"}
USED = ("max_text_chars", "po_pattern", "pomrp_pattern", "ticket_error", "ticket_read",
        "text_too_long", "comment_bodies", "comment_kept", "comment_too_long", "comment_text", "main_text",
        "text_pos", "text_pomrps", "desc_code_count", "comment_code_count")


def _pack() -> dict:
    return json.loads((PACKS / "ams-w6-access-config-admin.json").read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _facts(wf: dict) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")


def _derive(*, description: str = DESC_NO_CODE, summary: str = "NCC không thấy PO",
            comments: list | None = None, excluded: str = "", error: str = "") -> dict:
    exprs: dict = {}
    for d in _facts(_wf())["params"]["derivations"]:
        exprs.setdefault(d["as"], d["expr"])  # the trailing ``None`` rows only drop raw inputs
    col = {"summary": summary, "description": description, "comments": comments,
           "excluded_indexes": excluded, "error": error}
    for name in USED:
        col[name] = evaluate(exprs[name], {"col": col})
    return col


def _codes(**kw) -> list:
    col = _derive(**kw)
    return list(dict.fromkeys(col["text_pos"] + col["text_pomrps"]))  # s02d khử trùng như vậy


def test_a_po_the_requester_adds_in_a_comment_is_read():
    assert _codes(comments=[BOT, HUMAN], excluded="0") == [PO]


def test_a_pomrp_id_in_a_comment_is_read():
    assert _codes(comments=[{"body": "Id POMRP: 123456"}]) == ["123456"]


def test_a_po_inside_the_bots_own_comment_is_not_read():
    # bot đăng dưới tên Monitor ⇒ loại theo SỔ (excluded_indexes), không theo tên tác giả
    assert _codes(comments=[BOT], excluded="0") == []
    # sổ rỗng (guard bỏ qua ib_comment_history) ⇒ mọi bình luận đều đọc
    assert _codes(comments=[BOT]) == [PO2]


def test_the_description_code_still_wins_the_order_and_is_not_doubled():
    assert _codes(description=f"Thiếu {PO}", comments=[HUMAN]) == [PO]
    assert _codes(description=f"Thiếu {PO2}", comments=[HUMAN]) == [PO2, PO]  # nhiều mã ⇒ s02d tra tới 5 mã (codes_capped)
    assert _codes(description=f"Thiếu {PO}", comments=[BOT], excluded="0") == [PO]


def test_the_old_sources_still_work_and_no_code_still_asks():
    assert _codes(description=f"Thiếu {PO}", comments=None) == [PO]
    assert _codes(comments=[]) == []
    assert _codes(comments=[{"body": "em đã gửi lại"}, None]) == []


def test_a_long_description_does_not_blank_the_comments_and_vice_versa():
    long_desc = "x " * 6000 + PO2
    col = _derive(description=long_desc, comments=[HUMAN])
    assert col["text_too_long"] == 1 and col["comment_too_long"] == 0
    assert col["text_pos"] == [PO]  # mô tả quá dài vẫn bỏ như cũ, bình luận vẫn đọc
    col = _derive(description=f"Thiếu {PO}", comments=[{"body": "y " * 6000 + PO2}])
    assert col["text_too_long"] == 0 and col["comment_too_long"] == 0
    assert col["text_pos"] == [PO]  # một bình luận dài chỉ bị cắt ở max_text_chars, mô tả vẫn đọc


def test_a_late_comment_with_the_code_is_read_after_many_long_comments():
    longs = [{"body": f"dòng {n} " + "z " * 3000} for n in range(4)]
    col = _derive(comments=longs + [{"body": f"Chị gửi lại mã PO: {PO}"}])
    assert col["comment_too_long"] == 1  # bình luận cũ bị bỏ để vừa tổng 10000
    assert col["text_pos"] == [PO]
    # ... và bình luận bot (loại theo sổ) không chiếm chỗ của bình luận người
    bot = {"body": f"AMS: {PO2} " + "b " * 5000}
    col = _derive(comments=[HUMAN, bot], excluded="1")
    assert col["text_pos"] == [PO]


def test_code_source_names_where_the_code_came_from():
    def source(**kw) -> str:
        col = _derive(**kw)
        exprs = {d["as"]: d["expr"] for d in _step_s02d()["params"]["derivations"]}
        row = {"has_typed": 0, "file_codes": [], "desc_code_count": col["desc_code_count"],
               "comment_code_count": col["comment_code_count"]}
        return evaluate(exprs["code_source"], {"col": row})

    assert source(description=f"Thiếu {PO}") == "tiêu đề + mô tả"
    assert source(comments=[HUMAN]) == "bình luận"
    assert source(description=f"Thiếu {PO}", comments=[{"body": PO2}]) == "tiêu đề + mô tả + bình luận"
    assert source() == ""


def _step_s02d() -> dict:
    return next(s for s in _wf()["definition"]["steps"] if s["id"] == "s02d_po_codes")


def test_an_unreadable_ticket_reads_nothing():
    assert _codes(comments=[HUMAN], error="timeout") == []


def test_the_shared_bot_comment_block_is_wired():
    wf = _wf()
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index("s00b_ticket_facts")
    row = _facts(wf)["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    assert "ib_comment_history" in _facts(wf)["depends_on"]


def test_the_block_is_declared_in_the_fragment_and_the_versions_agree():
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_sr_12_1.json").read_text("utf-8"))
    assert "ams_agent_comments" in [b["block"] for b in frag["include_blocks"]]
    assert frag["workflow"]["version"] == _wf()["version"] == "2.2.1"
    assert _facts(frag["workflow"])["params"] == _facts(_wf())["params"]
    assert _facts(frag["workflow"])["inputs"] == _facts(_wf())["inputs"]


def test_no_derivation_name_is_defined_twice():
    # the engine refuses ("duplicate derivation output name") — only input columns may be reset to None
    names = [d["as"] for d in _facts(_wf())["params"]["derivations"]]
    inputs = set(_facts(_wf())["inputs"]["rows"][0])
    dups = {n for n in names if names.count(n) > 1}
    assert dups <= inputs, dups - inputs
