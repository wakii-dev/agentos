"""``comment_staleness`` — ``skip_awaiting_requester`` (spec ams-inc-03-1-aegis R-5, T-3).

A ticket whose newest ask for information ("xin ảnh") the requester (the ticket's reporter) has
not answered yet must not open a new run: the op DROPS it. Off by default — a published
library version keeps its behaviour byte-for-byte. The ask phrases and WHO may ask
(``asker_usernames``: usernames and/or the reserved ``"monitor"`` = the row's own Monitor) are
data params. An attachment of unknown owner/time is never used to drop a ticket (fail-safe).
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pandas as pd
import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

NOW = "2026-11-11T17:00:00+07:00"
BOT = "ams.bot"
ASK = ["vui lòng cung cấp ảnh", "xin ảnh"]


def _run(rows, **params):
    p = {"now": NOW, "stale_hours": 0, "max_len": 100, "ack_keywords": [],
         "bot_username": BOT, **params}
    return asyncio.run(_execute(p, pd.DataFrame(rows)))


async def _execute(params, df):
    from services.runtime.operations.comment_staleness import execute
    return await execute(params, df, OpContext(expr=ExprEngine()))


def _at(hours_ago):
    return (dt.datetime.fromisoformat(NOW) - dt.timedelta(hours=hours_ago)).isoformat()


def _c(author, hours_ago, body):
    """A comment as the aegis ``jira_get_issue`` answers it: ``author`` = display name,
    ``author_name`` = Jira username (what the op compares)."""
    return {"author": f"Tên hiển thị {author}", "author_name": author,
            "created": _at(hours_ago), "body": body}


def _att(author, hours_ago, name="anh.png"):
    """An attachment as aegis answers it (aegis !151): ``author`` display name,
    ``author_name`` username, ``created``."""
    return {"id": "1", "filename": name, "mime_type": "image/png", "size": 2048,
            "author": f"Tên hiển thị {author}", "author_name": author, "created": _at(hours_ago)}


def _ticket(comments, attachments=None, reporter="rep", monitor="mon"):
    row = {"key": "TADS-1", "assignee": "an", "monitor": monitor, "reporter": reporter,
           "comments": comments}
    if attachments is not None:
        row["attachments"] = attachments
    return row


ASK_TEXT = "Chào anh/chị, vui lòng cung cấp ảnh chuyển khoản để em kiểm tra."
ASK_COMMENT = _c(BOT, 5, ASK_TEXT)
#: The requester's original report. A bot comment never counts as a human one, so a ticket
#: needs this to be a candidate at all — what the rule decides is whether it is still kept.
REPORT = _c("rep", 9, "đơn không về shop")
ON = {"skip_awaiting_requester": True, "awaiting_requester_patterns": ASK,
      "asker_usernames": [BOT, "monitor"]}


def _keys(out):
    return list(out["key"])


# ── anchor = the newest ask (author in askers AND text matches) ───────────────────


def test_ask_and_requester_silent_is_dropped():
    assert _keys(_run([_ticket([_c("rep", 9, "đơn không về shop"), ASK_COMMENT])], **ON)) == []


def test_monitor_is_an_asker_via_the_reserved_value():
    ask = _c("mon", 5, ASK_TEXT)
    assert _keys(_run([_ticket([_c("rep", 9, "đơn không về shop"), ask])], **ON)) == []


def test_monitor_entry_reads_each_rows_own_monitor():
    mine = {**_ticket([_c("rep", 9, "x"), _c("mon-a", 5, ASK_TEXT)], monitor="mon-a"),
            "key": "A"}
    other = {**_ticket([_c("rep", 9, "x"), _c("mon-a", 5, ASK_TEXT)], monitor="mon-b"),
             "key": "B"}  # mon-a is NOT this ticket's Monitor ⇒ its text is nobody's ask
    assert _keys(_run([mine, other], **ON)) == ["B"]


def test_monitor_entry_on_a_row_without_a_monitor_adds_no_asker():
    ask = _c("mon", 5, ASK_TEXT)
    out = _run([_ticket([_c("rep", 9, "x"), ask], monitor=None)],
               **{**ON, "asker_usernames": ["monitor"]})
    assert _keys(out) == ["TADS-1"]


def test_literal_asker_list_without_monitor_ignores_the_monitors_ask():
    ask = _c("mon", 5, ASK_TEXT)
    out = _run([_ticket([_c("rep", 9, "x"), ask])], **{**ON, "asker_usernames": [BOT]})
    assert _keys(out) == ["TADS-1"]


def test_ask_text_from_someone_who_is_not_an_asker_is_not_an_ask():
    human_ask = _c("an", 5, ASK_TEXT)
    assert _keys(_run([_ticket([human_ask])], **ON)) == ["TADS-1"]


def test_asker_comment_without_the_ask_text_is_not_an_ask():
    chatter = _c(BOT, 5, "Em đã tiếp nhận ticket, đang kiểm tra.")
    assert _keys(_run([_ticket([_c("rep", 9, "đơn không về shop"), chatter])], **ON)) == [
        "TADS-1"]


def test_ask_match_is_accent_and_case_insensitive():
    ask = _c(BOT, 5, "Nhờ anh chị VUI LONG CUNG CAP ANH chuyển khoản.")
    assert _keys(_run([_ticket([REPORT, ask])], **ON)) == []


def test_newest_ask_is_the_anchor_and_a_later_non_ask_does_not_move_it():
    ask = _c(BOT, 8, ASK_TEXT)
    reply = _c("rep", 6, "đây ạ")           # answers the FIRST ask only …
    ask_again = _c("mon", 4, "Chưa thấy ảnh, vui lòng cung cấp ảnh giúp em")  # … newest ask
    chatter = _c(BOT, 1, "Em vẫn đang chờ anh/chị.")  # not an ask: anchor stays at ask_again
    assert _keys(_run([_ticket([ask, reply, ask_again, chatter])], **ON)) == []


def test_own_reminder_text_is_never_an_ask():
    reminder = _c(BOT, 5, "[~an] Ticket TADS-1 đã hơn 24 giờ chưa có trao đổi mới. "
                          "Vui lòng cung cấp ảnh.")
    out = _run([_ticket([_c("rep", 30, "đơn không về shop"), reminder])], **ON)
    assert _keys(out) == ["TADS-1"]


# ── requester activity after the anchor ───────────────────────────────────────────


def test_requester_comment_after_the_ask_keeps_the_ticket():
    out = _run([_ticket([REPORT, ASK_COMMENT, _c("rep", 2, "em gửi sau")])], **ON)
    assert _keys(out) == ["TADS-1"]


def test_requester_comment_before_the_ask_does_not_answer_it():
    out = _run([_ticket([REPORT, ASK_COMMENT])], **ON)
    assert _keys(out) == []


def test_requester_attachment_after_the_ask_keeps_the_ticket():
    out = _run([_ticket([REPORT, ASK_COMMENT], [_att("rep", 1)])], **ON)
    assert _keys(out) == ["TADS-1"]


def test_requester_attachment_before_the_ask_does_not_answer_it():
    out = _run([_ticket([REPORT, ASK_COMMENT], [_att("rep", 8)])], **ON)
    assert _keys(out) == []


def test_attachment_by_someone_else_does_not_answer_the_ask():
    assert _keys(_run([_ticket([REPORT, ASK_COMMENT], [_att("an", 1)])], **ON)) == []


def test_someone_else_commenting_does_not_answer_the_ask():
    out = _run([_ticket([REPORT, ASK_COMMENT, _c("an", 2, "đang chờ khách gửi ảnh")])], **ON)
    assert _keys(out) == []


@pytest.mark.parametrize("attachment", [
    {"id": "1", "filename": "a.png", "author": "Tên hiển thị rep", "author_name": "rep"},
    {"id": "1", "filename": "a.png", "author": "Tên hiển thị rep",
     "created": "2026-11-11T16:00:00+07:00"},  # no author_name
    {"id": "1", "filename": "a.png"},  # neither
    {"id": "1", "filename": "a.png", "author_name": "", "created": None},  # empty values
    {"id": "1", "filename": "a.png", "author": "rep",
     "created": "2026-11-11T09:00:00+07:00"},  # display field only (and older than the ask)
], ids=["no-created", "no-author-name", "neither", "empty", "display-name-only"])
def test_attachment_of_unknown_owner_or_time_keeps_the_ticket(attachment):
    """Fail-safe: it cannot be placed after/before the ask, so it is never used to drop."""
    out = _run([_ticket([REPORT, ASK_COMMENT], [attachment])], **ON)
    assert _keys(out) == ["TADS-1"]


def test_attachment_without_a_time_even_from_someone_else_keeps_the_ticket():
    undated_other = {"id": "1", "filename": "a.png", "author": "Tên hiển thị an",
                     "author_name": "an"}
    assert _keys(_run([_ticket([REPORT, ASK_COMMENT], [undated_other])], **ON)) == ["TADS-1"]


def test_attachment_owner_is_matched_by_username_not_by_display_name():
    """The reporter's DISPLAY name equals the attachment's ``author`` here, yet the attachment
    belongs to someone else (``author_name``): it does not answer the ask."""
    other = {**_att("an", 1), "author": "Tên hiển thị rep"}
    assert _keys(_run([_ticket([REPORT, ASK_COMMENT], [other])], **ON)) == []


def test_ticket_without_a_resolvable_reporter_is_not_dropped():
    comments = [_c("an", 9, "đơn không về shop"), ASK_COMMENT]
    assert _keys(_run([_ticket(comments, reporter=None)], **ON)) == ["TADS-1"]


def test_other_tickets_in_the_same_table_are_unaffected():
    other = {**_ticket([_c("an", 9, "lỗi vẫn còn")]), "key": "TADS-2"}
    out = _run([_ticket([REPORT, ASK_COMMENT]), other], **ON)
    assert _keys(out) == ["TADS-2"]


# ── off by default ────────────────────────────────────────────────────────────────


def test_off_by_default_is_the_published_behaviour():
    rows = [_ticket([_c("rep", 9, "đơn không về shop"), ASK_COMMENT])]
    for kwargs in ({}, {"skip_awaiting_requester": False, **{
            k: v for k, v in ON.items() if k != "skip_awaiting_requester"}}):
        out = _run(rows, **kwargs)
        assert _keys(out) == ["TADS-1"]
        assert out.iloc[0]["last_comment_author"] == "rep"  # the bot comment still never counts


# ── misconfiguration fails loud ───────────────────────────────────────────────────


@pytest.mark.parametrize("bad", [
    {"skip_awaiting_requester": "true", "awaiting_requester_patterns": ASK,
     "asker_usernames": [BOT]},
    {"skip_awaiting_requester": True, "asker_usernames": [BOT]},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": [],
     "asker_usernames": [BOT]},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": ["  "],
     "asker_usernames": [BOT]},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": ASK},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": ASK,
     "asker_usernames": []},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": ASK,
     "asker_usernames": ["  ", ""]},
    {"skip_awaiting_requester": True, "awaiting_requester_patterns": ASK,
     "asker_usernames": BOT},
])
def test_misconfigured_rule_fails_loud(bad):
    with pytest.raises(OperationError, match="skip_awaiting_requester|awaiting_requester|asker"):
        _run([_ticket([ASK_COMMENT])], **bad)


def test_the_rule_no_longer_needs_bot_username():
    out = _run([_ticket([_c("mon", 5, ASK_TEXT)])], **{**ON, "bot_username": "",
                                                        "asker_usernames": ["monitor"]})
    assert _keys(out) == []


def test_attachments_must_be_a_list_when_the_rule_is_on():
    with pytest.raises(OperationError, match="attachments"):
        _run([_ticket([ASK_COMMENT], "not-a-list")], **ON)
