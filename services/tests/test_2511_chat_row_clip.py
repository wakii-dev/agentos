"""#2511 (vận hành 26/11, TADS-67691) — the chat message of a run lists its inputs; a long one (W1-02
«Tóm tắt kết quả kiểm tra») was cut at 200 characters mid-sentence («… AR chưa có phiếu chi ⇒»).

Red when reverted (``chat_run_followup._clip``): a long value ends at a line / sentence / word boundary
with «…», never with a dangling «⇒»; a short value is unchanged.
"""
from __future__ import annotations

from services.runtime.ai.chat_run_followup import ROW_VALUE_CHARS, _clip, request_rows

NOTE = ("Kiểm 2 đơn:\n- Đơn 80202858161794997035707: trạng thái Cancelled; huỷ / sửa lần cuối "
        "2026-11-18 17:23 bởi 42109, lý do huỷ: Bị hủy do yêu cầu của khách hàng; thanh toán: chưa có; "
        "AR chưa có phiếu chi ⇒ đơn đã huỷ nhưng AR chưa có phiếu chi.\n- Đơn 80006515231794997471446: "
        "trạng thái Confirmed ⇒ đơn chưa huỷ.")


def test_a_long_value_ends_on_a_boundary_with_an_ellipsis():
    got = _clip(NOTE)
    assert got.endswith(" …") and len(got) <= ROW_VALUE_CHARS + 2
    assert not got[:-2].rstrip().endswith(("⇒", ";", ":"))
    assert NOTE.startswith(got[:-2].rstrip())


def test_a_short_value_is_unchanged():
    assert _clip("PL1.1") == "PL1.1"


def test_the_message_rows_use_it():
    definition = {"inputs": [{"name": "ticket_note", "label": "Tóm tắt kết quả kiểm tra"}]}
    ((label, value),) = request_rows(definition, {"ticket_note": NOTE})
    assert label == "Tóm tắt kết quả kiểm tra" and value == _clip(NOTE) and value.endswith(" …")
