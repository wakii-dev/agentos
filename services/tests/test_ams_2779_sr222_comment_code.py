"""#2779 — vận hành chị Ngân 07/12 (SR-22.2).

TADS-68406: AgentOS asked for «mã đơn hàng Long Châu (23 chữ số)», the requester (not the Reporter) answered with the code in
a comment, and the re-run still asked again: SR-22.2 read the code only from the ``order_code`` input, which W1-01 fills
from the title / description / attachment, never from a comment. SR-22.2 1.3.0 takes the code from the comments posted
AFTER the latest ask («nhờ Requester bổ sung … mã đơn hàng Long Châu», recognised by its words, not by the ticket's
Monitor — W2 signs as the chosen Monitor, never the ticket's), by anyone but whoever posted that ask: exactly one code ⇒
used; none or several ⇒ asked again as before.

TADS-68407: an order RSA does not return is told to the Reporter in AMS's own words.

Offline, no DB.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
MONITOR = "106123"
ASK = {"author_name": MONITOR, "created": "2026-12-07T21:25:51.387+0700",
       "body": "Chưa đủ cơ sở để kiểm tra, nhờ Requester bổ sung thêm thông tin như sau: mã đơn hàng Long Châu (23 chữ số)."}
CODE = "80006293511794816299577"


def _wf() -> dict:
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_22_2")


def _steps() -> dict:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(step_id: str, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[step_id]["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _facts(code_in: str = "", comments: list | None = None, **over) -> dict:
    row = {"code_in": code_in, "comments": comments or [], "description": "Mã CTKM: KM-1026-057",
           "summary": "Nhờ kiểm tra thông tin khuyến mãi của đơn", "goal": "", "input_codes": [], "key": "k",
           "monitor_email": "m@x", "req_present": [1, 1, 1], "req_rules": [], "text": "Mã CTKM: KM-1026-057",
           "ticket_error": "", **over}
    return _derive("s00b_ticket_facts", row)


def _reply(body: str, author: str = "quyenltt", at: str = "2026-12-07T21:26:46.380+0700") -> dict:
    return {"author_name": author, "created": at, "body": body}


def test_fix_a_code_answered_in_a_comment_after_the_ask_is_used():
    got = _facts(comments=[ASK, _reply(CODE + "\r\n\r\n ")])
    assert (got["code"], got["code_valid"], got["code_from_comment"]) == (CODE, 1, 1)
    assert got["lookup"] == [{"order_code": CODE, "monitor_email": "m@x"}]


def test_the_ticket_code_wins_over_a_comment():
    other = "80006293511794816299578"
    got = _facts(code_in=CODE, comments=[ASK, _reply(other)])
    assert (got["code"], got["code_from_comment"]) == (CODE, 0)


def test_no_ask_or_a_comment_before_the_ask_or_by_the_monitor_does_not_count():
    assert _facts(comments=[_reply(CODE)])["code_valid"] == 0  # AgentOS never asked
    before = _reply(CODE, at="2026-12-07T21:00:00.000+0700")
    assert _facts(comments=[before, ASK])["code_valid"] == 0
    assert _facts(comments=[ASK, _reply(CODE, author=MONITOR)])["code_valid"] == 0


def test_a_requester_comment_naming_the_order_is_not_taken_for_the_ask():
    reply = _reply("Mã đơn hàng Long Châu: " + CODE)
    got = _facts(comments=[ASK, reply])
    assert (got["ask_by"], got["code"], got["code_valid"]) == (MONITOR, CODE, 1)
    assert _facts(comments=[reply])["code_valid"] == 0


def test_two_different_codes_are_asked_again():
    got = _facts(comments=[ASK, _reply(CODE), _reply("80006293511794816299578", at="2026-12-07T21:30:00.000+0700")])
    assert (got["code_valid"], got["code_from_comment"]) == (0, 0)
    assert _facts(comments=[ASK, _reply(CODE), _reply("lại: " + CODE)])["code_valid"] == 1  # the same code twice is one


def test_the_inputs_feed_the_comments_and_the_monitor():
    row = _steps()["s00b_ticket_facts"]["inputs"]["rows"][0]
    assert row["code_in"] == "${s00p_chat_inputs.rows_derived.0.code}"
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert "monitor_name" not in row  # the ask is recognised by its words (test_ams_monitor_chosen_w2)
    text = _steps()["s03d_ticket_text"]["inputs"]["rows"][0]
    assert text["reporter_name"] == "${s00a_jira_get_issue.reporter_name?}"


def _note(check_id: str, reporter: str = "chiennd22") -> str:
    text = _steps()["s03d_ticket_text"]["inputs"]["rows"][0]
    row = {k: None for k in text}
    row.update({"check_id": check_id, "code_valid": 1, "order_code": CODE, "order_mismatch": 0, "missing": [],
                "ticket_unread": 0, "ticket_unread_text": "", "reporter_name": reporter, "issue_key": "TADS-68407",
                "issue_type": "Support Request", "code_from_comment": 0})
    return _derive("s03d_ticket_text", row)["monitor_note"]


def test_fix_an_order_rsa_does_not_return_is_told_in_ams_words():
    note = _note("order_not_found")
    assert f"Dear [~chiennd22], check thấy đơn hàng {CODE} không tồn tại, nhờ anh/chị check lại giúp em." in note
    assert "RSA Thuốc không trả đơn" not in note
    assert "Dear anh/chị, check thấy đơn hàng" in _note("order_not_found", reporter="")


def test_versions():
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    overlay = json.loads((PACKS / "authoring/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_sr_22_2.json").read_text("utf-8"))
    assert _wf()["version"] == frag["workflow"]["version"] == "1.7.0"  # 1.6.0 / 1.7.0: #3379
    assert _wf() == frag["workflow"]
    assert pack["pack_version"] == overlay["pack"]["pack_version"] == "0.7.105"  # pin cũ 0.7.53 đã lạc hậu từ lâu (#3379)
