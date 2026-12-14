"""#3100 (spec ams-image-link-reupload): an image pasted as a LINK (Jira markup ``!https://…!``,
e.g. copied from FPT Chat — a signed URL that expires in 1 hour) is not an attachment, so no
image step can read it. Owner 2026-12-11: the link does not count as an image; when the ticket
still lacks an image and a human comment after the bot's last one (#3157; no bot comment ⇒ every
human comment; no comment ⇒ the description) carries an image link, W1-01 asks the reporter to attach the image with "Drop files to attach, or browse".
A ticket that has enough attached images goes on whatever links it also carries.

Reproduced on TADS-68708 (INC-06.1 ``run_90512b10b838482b``): a link-only comment counted as an
image (``ams_ticket_required_check@1.4.0`` n_inline_images, ``s03i_req_classify`` n_inline).
Red when reverted: W1-01 back on 1.4.0 / n_inline counted ⇒ link-only tickets are "complete".
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2333_required_data import IMG, ORDER_LC, _run, lib  # noqa: F401

ASK = ('nhờ anh/chị đính kèm hình ảnh lên description bằng cách "Drop files to attach, '
       'or browse" giúp em. Em cảm ơn nhé.')
TEXT = f"Đơn {ORDER_LC} lỗi"


def _link(n: str = "a") -> dict:
    return {"body": f"!https://cvx-prod.example.com/room/{n}.png?X-Amz-Expires=3600&x-id=GetObject!",
            "created": "2026-12-11T04:10:00.000+0000", "author": "66656"}


def _text(body: str) -> dict:
    return {"body": body, "created": "2026-12-11T04:20:00.000+0000", "author": "66656"}


def _req(v: dict) -> dict:
    return v["s03r_required"]["rows_derived"][0]


def _ask(v: dict) -> dict:
    return v["s05a_ask_text"]["rows_derived"][0]


@pytest.mark.parametrize("use_case", ["INC-24.1", "INC-08.1", "INC-06.1"])
def test_link_only_ticket_is_not_complete_and_asks_to_attach(lib, use_case):
    """R-1/R-2/R-3: image row (INC-24.1), image/clip row (INC-08.1) and the workflow-checked
    image rows of INC-06.1 (``image_row``): a link is not an image ⇒ incomplete ⇒ the ask."""
    v = _run(lib, use_case, text=TEXT, comments=[_link("a"), _link("b")])
    assert _req(v)["complete"] == 0
    assert _req(v)["image_link_only"] == 1
    body = _ask(v)["body"]
    assert body == "Dear anh/chị [~nvmau02], " + ASK, body


def test_attached_images_win_over_links(lib):
    """R-1: enough attached images ⇒ complete, no ask, whatever links the ticket carries."""
    v = _run(lib, "INC-24.1", text=TEXT, attachments=IMG, comments=[_link("a")])
    assert _req(v)["image_link_only"] == 0
    assert "ảnh" not in _req(v)["missing_text"]


def test_link_then_text_reply_still_counts(lib):
    """R-2 (#3157): no bot comment yet, a link then a text reply ⇒ the link ask (every human
    comment counts, not only the latest)."""
    v = _run(lib, "INC-24.1", text=TEXT, comments=[_link("a"), _text("em gửi rồi ạ")])
    assert _req(v)["complete"] == 0
    assert _req(v)["image_link_only"] == 1
    assert _ask(v)["body"].endswith(ASK)


def test_link_with_text_in_the_latest_comment_counts(lib):
    """R-2: owner — a link with words around it still is a link comment."""
    c = _link("a")
    c["body"] = "đây ạ " + c["body"] + " anh xem giúp"
    v = _run(lib, "INC-24.1", text=TEXT, comments=[c])
    assert _req(v)["image_link_only"] == 1


def test_no_comment_link_in_description(lib):
    """R-2: no comment yet ⇒ the description decides."""
    v = _run(lib, "INC-24.1", text=TEXT + " " + _link("a")["body"])
    assert _req(v)["image_link_only"] == 1
    assert _ask(v)["body"].endswith(ASK)


ASK_AT = "2026-12-11T04:11:00.000+0000"
#: the AgentOS comment ledger (``ticket_agent_comments``): the bot's own ask is known by its time + id
LEDGER = [{"created": "2026-12-11T04:11:00.000000Z", "id": "c-ask"}]


def _asked(first: dict) -> dict:
    return {"id": "c-ask", "body": _ask(first)["body"], "created": ASK_AT, "author": "106123"}


def test_reporter_pastes_a_link_again_is_asked_again(lib):
    """R-4: the bot asked, the reporter pasted a link AGAIN (later) ⇒ the ask is posted again."""
    first = _run(lib, "INC-24.1", text=TEXT, comments=[_link("a")])
    again_link = dict(_link("b"), created="2026-12-11T05:00:00.000+0000")
    again = _run(lib, "INC-24.1", text=TEXT, comments=[_link("a"), _asked(first), again_link],
                 agent_comment_times=LEDGER)
    assert _req(again)["image_link_only"] == 1
    assert _ask(again)["posted_before"] == 0


def test_nothing_new_after_the_ask_is_not_posted_twice(lib):
    """R-4 / AD-1: the bot's own ask is the latest comment ⇒ it is skipped (ledger), the link
    before it still decides, and the same ask is not posted twice."""
    first = _run(lib, "INC-24.1", text=TEXT, comments=[_link("a")])
    again = _run(lib, "INC-24.1", text=TEXT, comments=[_link("a"), _asked(first)],
                 agent_comment_times=LEDGER)
    assert _req(again)["image_link_only"] == 1
    assert _ask(again)["posted_before"] == 1


def _bot_ask() -> dict:
    return {"id": "c-ask", "body": "AMS đã tiếp nhận ticket. … thiếu ảnh", "created": ASK_AT,
            "author": "106123"}


def test_tads_68884_links_then_text_after_the_bot_ask(lib):
    """#3157 / TADS-68884 (INC-06.1): the bot asked for images, the reporter pasted two links
    then wrote «Đã bổ sung…» ⇒ still link-only ⇒ the upload ask. Red on 1.5.0 (latest only)."""
    after = [dict(_link("a"), created="2026-12-11T04:12:00.000+0000"),
             dict(_link("a"), created="2026-12-11T04:13:00.000+0000"),
             dict(_text("Đã bổ sung, nhờ team xem còn thiếu gì không nhé"),
                  created="2026-12-11T04:14:00.000+0000")]
    v = _run(lib, "INC-06.1", text=TEXT, comments=[_bot_ask(), *after],
             agent_comment_times=LEDGER)
    assert _req(v)["complete"] == 0
    assert _req(v)["image_link_only"] == 1
    assert _ask(v)["body"] == "Dear anh/chị [~nvmau02], " + ASK, _ask(v)["body"]


def test_link_only_before_the_bot_ask_does_not_count(lib):
    """#3157 R-2: the link came BEFORE the bot's last comment and only text after it ⇒ the
    ordinary ask (old links were already answered by that comment)."""
    before = dict(_link("a"), created="2026-12-11T04:05:00.000+0000")
    reply = dict(_text("em gửi rồi ạ"), created="2026-12-11T04:20:00.000+0000")
    v = _run(lib, "INC-24.1", text=TEXT, comments=[before, _bot_ask(), reply],
             agent_comment_times=LEDGER)
    assert _req(v)["complete"] == 0
    assert _req(v)["image_link_only"] == 0
    assert ASK not in _ask(v)["body"]
