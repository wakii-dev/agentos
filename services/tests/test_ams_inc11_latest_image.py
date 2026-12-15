"""INC-11.1 2.9.0 (VADS-35432, VADS-35437): after the image ask, the image gate reads only the images the requester
supplied after it.

Bug, reproduced on CI 2026-12-11: the requester first attached another order's screenshot, the bot (posting as the
Monitor) asked for the right image, the requester attached it (35437) or pointed to an existing attachment in a comment
(35432, ``!screenshot-2.png!``). Every next run read ALL images again, so the old other-order screenshot kept the
verdict on «ask again» for ever.

One source: ``s00c_image_candidates``. ``ask_at`` is the latest Monitor comment carrying the image-ask template (same
idea as INC-19.1 ``s00b_ticket_facts.ask_at``); images attached after it by anyone but the Monitor, or embedded in a
non-Monitor comment after it, are the only ones read. No such image ⇒ every image, as before. Data is synthetic."""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2700_inc11_image_gate import _steps
from services.tests.test_s3_w2_golden import _pack

MON, REP, OTHER = "900001", "900002", "900003"
ASK_OTHER = ("Dear anh/chị [~900002], Ảnh đính kèm đang là đơn 99000000000000000000002, không phải đơn "
             "99000000000000000000001 ghi trên ticket. Nhờ anh/chị check lại thông tin báo lỗi đang không khớp với thông "
             "tin check được trên hệ thống. Nếu vẫn tiếp tục có nhu cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ "
             "upload lại hình ảnh đính kèm cho chính xác ạ.")
ASK_NOERR = ("Dear anh/chị [~900002], Ảnh đính kèm chưa thấy thông báo lỗi của đơn 99000000000000000000001. Nhờ anh/chị "
             "cung cấp thêm giúp AMS hình ảnh/video thao tác vấn đề đang gặp phải để thuận tiện cho việc kiểm tra và tái "
             "hiện lỗi lại trên hệ thống.")
_ENGINE = ExprEngine()


def _att(i: int, name: str, at: str, who: str = REP) -> dict:
    return {"id": str(i), "filename": name, "mime_type": "image/png", "size": 1000, "author_name": who,
            "created": f"2026-12-11T{at}.000+0700"}


def _com(body: str, at: str, who: str) -> dict:
    return {"body": body, "author_name": who, "created": f"2026-12-11T{at}.000+0700"}


def _s00c(attachments, comments, monitor=MON, n_orders=None) -> dict:
    col = {"attachments": attachments, "go_in": 1, "comments": comments, "monitor_name": monitor, "n_orders": n_orders}
    for d in _steps(_pack())["s00c_image_candidates"]["params"]["derivations"]:
        expr = d["expr"].replace("${tenant.image_max_bytes}", "").replace("${tenant.image_max_px}", "")
        col[d["as"]] = _ENGINE.evaluate(expr, {"col": col})
    return col


def _read(attachments, comments, monitor=MON) -> list[str]:
    return [i["filename"] for i in _s00c(attachments, comments, monitor)["image_items"]]


OLD = [_att(1, "screenshot-1.png", "13:58:35"), _att(2, "screenshot-2.png", "13:58:44")]


def test_vads_35437_a_new_attachment_after_the_ask_is_the_only_image_read():
    att = OLD + [_att(3, "screenshot-3.png", "14:06:27")]
    com = [_com(ASK_OTHER, "14:05:37", MON), _com("Dear [~900001], anh đính kèm hình", "14:06:37", REP)]
    assert _read(att, com) == ["screenshot-3.png"]


def test_vads_35432_an_existing_attachment_pointed_to_after_the_ask_is_the_only_image_read():
    com = [_com(ASK_OTHER, "14:05:37", MON), _com("!screenshot-2.png! Dear [~900001], anh đính kèm ảnh", "14:07:00", REP)]
    assert _read(OLD, com) == ["screenshot-2.png"]
    thumb = [_com(ASK_NOERR, "14:05:37", MON), _com("!screenshot-1.png|thumbnail! đây ạ", "14:07:00", REP)]
    assert _read(OLD, thumb) == ["screenshot-1.png"]
    bang = [_com(ASK_OTHER, "14:05:37", MON), _com("Dạ anh gửi lại ạ! !screenshot-2.png! nhé!", "14:07:00", REP)]
    assert _read(OLD, bang) == ["screenshot-2.png"]  # review P2: a stray «!» before the embed never eats it


@pytest.mark.parametrize("com", [
    [],  # no ask at all
    [_com(ASK_OTHER, "14:05:37", MON), _com("Dear [~900001], anh gửi lại ảnh đúng", "14:06:37", REP)],  # reply, no image
    [_com(ASK_OTHER, "14:05:37", MON), _com("!screenshot-4.png! ảnh đúng", "14:06:37", REP)],  # embed of a file not on the ticket
    [_com(ASK_OTHER, "14:05:37", "")],  # unknown author: never taken as the Monitor
], ids=["no-ask", "reply-without-image", "missing-embed", "no-author"])
def test_with_no_image_after_the_ask_every_image_is_read_as_before(com):
    assert _read(OLD, com) == ["screenshot-1.png", "screenshot-2.png"]


def test_a_monitor_comment_that_is_not_the_image_ask_does_not_move_the_ask():
    att = OLD + [_att(3, "screenshot-3.png", "14:06:27")]
    com = [_com(ASK_OTHER, "14:05:37", MON), _com("Đã chuyển team dự án kiểm tra.", "14:10:00", MON),
           _com("Em xem giúp anh với", "14:11:00", OTHER)]
    assert _read(att, com) == ["screenshot-3.png"]


def test_the_latest_ask_wins_and_a_monitor_upload_is_never_the_requester_s_image():
    att = OLD + [_att(3, "screenshot-3.png", "14:06:27"), _att(4, "screenshot-4.png", "14:20:00"),
                 _att(5, "ghi-chu.png", "14:21:00", MON)]
    com = [_com(ASK_OTHER, "14:05:37", MON), _com(ASK_NOERR, "14:15:00", MON)]
    assert _read(att, com) == ["screenshot-4.png"]
    nobody = OLD + [_att(6, "khong-ro.png", "14:30:00", "")]
    assert _read(nobody, com) == ["screenshot-1.png", "screenshot-2.png", "khong-ro.png"]  # no author ⇒ not fresh (INC-19.1)


def test_with_several_orders_every_image_is_read_and_the_new_ones_are_marked():
    # #3127: an order's old error image must still count after the ask for the other order's image
    att = OLD + [_att(3, "screenshot-3.png", "14:06:27")]
    com = [_com(ASK_NOERR, "14:05:37", MON)]
    two = _s00c(att, com, n_orders=2)
    assert [i["filename"] for i in two["image_items"]] == ["screenshot-1.png", "screenshot-2.png", "screenshot-3.png"]
    assert two["new_files"] == ["screenshot-3.png"]
    # the marks use the same names the gate's per-image rows carry (s02c image_texts file = image_items filename)
    assert set(two["new_files"]) <= {i["filename"] for i in two["image_items"]}
    one = _s00c(att, com, n_orders=1)
    assert [i["filename"] for i in one["image_items"]] == ["screenshot-3.png"]  # one order: #3097 unchanged


def test_the_workflow_version_is_bumped():
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_11_1")
    assert wf["version"] == "2.13.1"
