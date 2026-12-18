"""#3046 (B 2026-12-10) — the approval mail of SR-06.1 / SR-07.1 / SR-08.1, new layout.

Layout updated by #3205 (R-42..R-45): subject ``[Request - Data - <ICT|VAC|THUỐC>] Hỗ trợ xuất data
<purpose> - <period>``; ``Dear anh/chị,``; requester / confirmer (comment) / AMS owner are
name - email - title; purpose, rule (period + rule), template as a table of column names,
ticket link. A title that is not found stays empty. Every value is escaped; only
the platform's own table / link markup is HTML. Helpers come from ``test_ams_2613_w7_flow``.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2613_w7_flow import _mail_of, _pack, comment, run

WFS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
LABEL = {"wf_ams_sr_06_1": "ICT", "wf_ams_sr_07_1": "VAC", "wf_ams_sr_08_1": "THUỐC"}
_PLATFORM_TAG = re.compile(r"<(?!br>|/?(?:table|tr|th|b)\b|a href=|/a>)[^>]*>")


def _mail(v: dict) -> dict:
    return v["ib_mail"]["rows_derived"][0]


@pytest.mark.parametrize("wf_id", WFS)
def test_subject_and_greeting_per_chain(wf_id):
    mail = _mail(run(wf_id, reporter="NV-MOCK-2602"))
    assert mail["mail_subject"] == (f"[Request - Data - {LABEL[wf_id]}] Hỗ trợ xuất data "
                                    "Báo cáo doanh thu (mẫu) - tháng 10/2026")  # #3205
    assert mail["mail_body_html"].startswith("Dear anh/chị,<br>\n")
    assert mail["mail_body_html"].rstrip().endswith("Em cảm ơn anh,")


def test_each_item_is_its_own_line_in_order():
    body = _mail(run(reporter="NV-MOCK-2602"))["mail_body_html"]
    heads = ["<b>Người yêu cầu:</b> ", "<b>Người confirm:</b> ", "<b>Mục đích:</b> ",
             "<b>Rule lấy:</b>", "+ Thời gian: ", "<b>Template:</b>", "AMS phụ trách: ",
             "Ticket: "]  # #3205
    at = [body.index(h) for h in heads]
    assert at == sorted(at)


def test_requester_and_ams_owner_are_name_email_title():
    v = run(reporter="NV-MOCK-2602")
    body = _mail(v)["mail_body_html"]
    people = {p["code"]: p for p in v["ib_titles"]["rows_derived"][0]["ranked"]}
    rep = people["NV-MOCK-2602"]
    assert (f"<b>Người yêu cầu:</b> {rep['name']} - {rep['email']} - {rep['title']}<br>"
            in body)  # #3205
    assert "AMS phụ trách: giamsatmau - giamsatmau@example.com<br>" in body
    mon = v["ib_titles"]["rows_derived"][0]["monitor_titles"]
    assert [m["code"] for m in mon] == ["giamsatmau"]  # looked up, kept out of «ranked»


def test_a_missing_title_is_left_empty_not_invented():
    mail = _mail_of(people=[{"code": "NV-MOCK-2602", "name": "Người Mẫu", "title": ""}],
                    monitor_people=[])
    assert "<b>Người yêu cầu:</b> Người Mẫu<br>" in mail["mail_body_html"]  # #3205: no email either
    assert re.search(r"AMS phụ trách: giamsatmau(<br>| - [^<]*<br>)", mail["mail_body_html"])


def test_a_comment_confirmer_is_name_email_title():
    v = run(reporter="NV-MOCK-2603",
            comments=[comment("NV-MOCK-2602", "Đồng ý, cf", name="Phó Phòng Mẫu")])
    assert v["ib_decide"]["rows_derived"][0]["outcome"] == "card"
    body = _mail(v)["mail_body_html"]
    assert re.search(r"<b>Người confirm:</b> Phó Phòng Mẫu - nv-mock-2602@mock\.example - [^<]+<br>",
                     body)  # #3205


def test_an_image_confirm_is_named_and_attached():
    v = run(reporter="NV-MOCK-2603", images={"confirm.png": "Re: xuất data — Đồng ý, A."})
    mail = _mail(v)
    assert "<b>Người confirm:</b> Ảnh xác nhận đính kèm<br>" in mail["mail_body_html"]  # #3133
    assert "confirm.png" in [a["filename"] for a in mail["mail_attachments"]]
    assert "confirm.png" in mail["attachment_names"]


def test_purpose_and_period_come_from_the_hand_off_else_see_the_ticket():
    body = _mail(run(reporter="NV-MOCK-2602"))["mail_body_html"]
    assert "<b>Mục đích:</b> " in body and "+ Thời gian: " in body
    empty = _mail_of(purpose="", purpose_found=None, period="", period_found=None)
    assert "<b>Mục đích:</b> (xem ticket)<br>" in empty["mail_body_html"]
    assert "+ Thời gian: (xem ticket)<br>" in empty["mail_body_html"]
    found = _mail_of(purpose="", purpose_found="Đối soát", period="", period_found="T10/2026")
    assert "<b>Mục đích:</b> Đối soát<br>" in found["mail_body_html"]
    assert "+ Thời gian: T10/2026<br>" in found["mail_body_html"]


def test_the_template_is_a_table_of_column_names():
    body = _mail_of(template_source="sheet", sheet_columns=["Mã cửa hàng", "Doanh thu"])[
        "mail_body_html"]
    assert "<tr><th>Mã cửa hàng</th><th>Doanh thu</th></tr></table>" in body
    none = _mail_of(template_source="image", sheet_columns=[])["mail_body_html"]
    assert "<table" not in none and "(xem ảnh template đính kèm)" in none


def test_every_value_is_escaped_only_platform_markup_is_html():
    evil = '<script>alert(1)</script>'
    mail = _mail_of(summary="S " + evil, reporter="R " + evil, purpose="P " + evil,
                    period="T " + evil, rule="X " + evil, template_source="sheet",
                    sheet_columns=["C " + evil],
                    people=[{"code": "NV-MOCK-2602", "name": "N " + evil, "title": "T " + evil}],
                    monitor_label="M " + evil, monitor_people=[])
    body = mail["mail_body_html"]
    assert "<script>" not in body and _PLATFORM_TAG.findall(body) == []
    assert body.count("&lt;script&gt;") >= 6
    assert "\r" not in mail["mail_subject"] and "\n" not in mail["mail_subject"]


def test_the_seed_rows_use_the_new_layout_and_only_known_variables():
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    assert chains["version"] == "1.6.0"  # #3318 subject; #3205 layout; #3045: row SR-20.1 + agree_* columns; #3133
    for row in chains["rows"]:
        assert row["mail_body_template"].startswith(
            "Dear anh,\n" if row["use_case"] == "SR-20.1" else "Dear anh/chị,\n")  # #3205
        # #3045: SR-20.1 (key phần mềm) has no purpose / period / template — the same layout otherwise
        w7 = row["use_case"] != "SR-20.1"
        for var in ("{requester}", "{confirm_block}", "{ams_owner}", "{export_rule}", "{issue_link}") + (
                ("{export_purpose}", "{export_period}", "{template_table}") if w7 else ()):
            assert var in row["mail_body_template"], var
        assert row["mail_to"] == row["mail_cc"] == []
    mail = _mail(run(reporter="NV-MOCK-2602"))
    assert mail["bad_vars"] == [] and mail["mail_state"] == "ready"
