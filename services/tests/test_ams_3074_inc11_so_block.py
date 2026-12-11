"""#3074 (VADS-35405, VADS-35406): one «SO:» label, then one order code per line ⇒ every code is an order (W1-01 1.128.0).

Real tickets (Jira table cell, CRLF): ``|SO: \\r\\n<code 1>\\r\\n<code 2>|``.
* VADS-35405 (W1-01 1.124.0, run_1ff75e82371a4d90): ``found`` = ["SO: \\r\\n<code 1>"] ⇒ only code 1 handed to INC-11.1.
* VADS-35406 (W1-01 1.125.1, run_cb0c9358060d4fb9): the AI-extracted ``provided.order_code`` = "<code 1>\\n<code 2>" ⇒ that
  two-line text became ``values.order_code`` ⇒ the RSA lookup found nothing ⇒ «Chưa kiểm được».
Root fix, ONE place (``s03r_required_values``, rows with ``max_values`` only): after a labelled code, the following lines that
hold only one code of the same length (and ``,``/``;`` codes on the same line) join the list; the AI value is split into codes
and only codes written in the ticket are kept; the value of a capped field is the first code of the list, never the raw AI text.
Codes are synthetic (``99…``). Offline (the real expression engine on the shipped pack); no database."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2333_required_data import IMG, _library, _run

UC = "INC-11.1"
A, B, C = "99000100081796717566770", "99001198231789787996925", "99002386961794978467564"
JIRA = ("|h3. +_*Mã shop*_+|shop: 58002|\r\n|h3. +_*SO*_+|SO: \r\n{codes}|\r\n|h3. +_*Mô tả lỗi (Actual)*_+|Nhờ anh chị kiểm tra "
        "đơn thu tiền mặt báo lỗi Pay_core.00907|\r\n|h3. +_*User 87333*_+|nvmau01|\r\n|h3. +_*OA*_+|5627635097197112190|")


@pytest.fixture(scope="module")
def lib():
    return _library()


def _row(lib, text: str, extracted: dict | None = None) -> dict:
    state = _run(lib, UC, project="VADS", text=text, attachments=IMG, extracted=extracted)
    return state["s03r_required_values"]["rows_derived"][0] | {"_blocked": state["s03_evaluator"]["verdict"]["blocked"]}


def test_vads_35405_one_label_then_a_code_per_line_hands_every_code(lib):
    """Was: order_codes None, order_code = code 1 only — red when the line continuation is reverted."""
    row = _row(lib, JIRA.format(codes=f"{A}\r\n{B}"))
    assert row["values"]["order_code"] == A and row["order_codes"] == [A, B] and row["_blocked"] == 0


def test_vads_35406_the_two_line_ai_value_is_never_the_order_code(lib):
    """Was: values.order_code = '<A>\\n<C>' (the raw AI text) — red when the capped value reverts to `provided`."""
    row = _row(lib, JIRA.format(codes=f"{A}\r\n{C}"), extracted={"order_code": f"{A}\n{C}"})
    assert row["values"]["order_code"] == A and row["order_codes"] == [A, C]


def test_ai_codes_count_only_when_written_in_the_ticket_and_the_value_is_one_code(lib):
    row = _row(lib, f"Mã đơn hàng: {A}", extracted={"order_code": f"{A}\n{B}"})   # B is not in the ticket ⇒ dropped
    assert row["values"]["order_code"] == A and row["order_codes"] is None


def test_comma_list_on_the_label_line_and_three_lines(lib):
    assert _row(lib, f"SO: {A}, {B}; {C}")["order_codes"] == [A, B, C]
    assert _row(lib, f"SO:\n{A}\n{B}\n{C}\nShop: 58002")["order_codes"] == [A, B, C]


def test_a_line_that_is_not_a_lone_code_of_the_same_length_ends_the_list(lib):
    """A phone / OA number right under the codes, or prose, is never an order code."""
    assert _row(lib, f"SO: {A}\n0362937981\n{B}")["order_codes"] is None
    assert _row(lib, f"SO: {A}\nNhờ kiểm tra {B}")["order_codes"] is None
    assert _row(lib, f"SO: {A}\n\nGhi chú\n{B}")["order_codes"] is None


def test_more_than_the_cap_in_one_block_still_asks_to_split(lib):
    codes = [f"990000000000000000000{i:02d}" for i in range(6)]
    row = _row(lib, "SO:\n" + "\n".join(codes))
    assert row["over_cap"][0] == 1 and row["values"]["order_code"] == "" and row["_blocked"] == 1


def test_a_multi_code_ai_value_with_no_code_in_the_ticket_is_no_value_and_a_padded_single_code_is_one_code(lib):
    """Review P2/P3: «A\\nB» not written in the ticket ⇒ '' (asks), never the raw text; «X\\n» is still the one AI code."""
    assert _row(lib, "SO: (xem ảnh)", extracted={"order_code": f"{A}\n{B}"})["values"]["order_code"] == ""
    assert _row(lib, f"Mã phiếu khám: TK-Mau-123\nMã đơn hàng: {C}", extracted={"order_code": "Vac-Provided-02\n"})["values"]["order_code"] in ("Vac-Provided-02\n", "Vac-Provided-02")
