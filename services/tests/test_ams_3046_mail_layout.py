"""#3046 (B 2026-12-10) — the approval mail of SR-06.1 / SR-07.1 / SR-08.1, new layout.

Subject ``[Request - Data - <ICT|VAC|Thuốc>] Hỗ trợ xuất data <ticket title>``; ``Dear anh,``;
one line per item: requester, confirmer (comment: code - name - title; image: attached),
AMS owner (the Monitor: code - name - title), purpose, rule, period, template as a table of
column names, ticket link. A title that is not found stays empty. Every value is escaped; only
the platform's own table / link markup is HTML. Helpers come from ``test_ams_2613_w7_flow``.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2613_w7_flow import _mail_of, _pack, comment, run

WFS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
LABEL = {"wf_ams_sr_06_1": "ICT", "wf_ams_sr_07_1": "VAC", "wf_ams_sr_08_1": "Thuốc"}
_PLATFORM_TAG = re.compile(r"<(?!br>|/?(?:table|tr|th)\b|a href=|/a>)[^>]*>")


def _mail(v: dict) -> dict:
    return v["ib_mail"]["rows_derived"][0]


@pytest.mark.parametrize("wf_id", WFS)
def test_subject_and_greeting_per_chain(wf_id):
    mail = _mail(run(wf_id, reporter="NV-MOCK-2602"))
    assert mail["mail_subject"] == (f"[Request - Data - {LABEL[wf_id]}] Hỗ trợ xuất data "
                                    "Xin xuất dữ liệu doanh thu (mẫu)")
    assert mail["mail_body_html"].startswith("Dear anh,<br>\n")
    assert mail["mail_body_html"].rstrip().endswith("Em cảm ơn anh,")


def test_each_item_is_its_own_line_in_order():
    body = _mail(run(reporter="NV-MOCK-2602"))["mail_body_html"]
    heads = ["Người yêu cầu: ", "Người confirm: ", "Người phụ trách AMS: ", "Mục đích: ",
             "Rule lấy data: ", "Thời gian lấy data: ", "Template:", "Ticket: "]
    at = [body.index("<br>\n" + h) for h in heads]
    assert at == sorted(at)


def test_requester_and_ams_owner_are_code_name_title():
    v = run(reporter="NV-MOCK-2602")
    body = _mail(v)["mail_body_html"]
    people = {p["code"]: p for p in v["ib_titles"]["rows_derived"][0]["ranked"]}
    rep = people["NV-MOCK-2602"]
    assert f"Người yêu cầu: NV-MOCK-2602 - {rep['name']} - {rep['title']}<br>" in body
    assert "Người phụ trách AMS: giamsatmau" in body
    mon = v["ib_titles"]["rows_derived"][0]["monitor_titles"]
    assert [m["code"] for m in mon] == ["giamsatmau"]  # looked up, kept out of «ranked»


def test_a_missing_title_is_left_empty_not_invented():
    mail = _mail_of(people=[{"code": "NV-MOCK-2602", "name": "Người Mẫu", "title": ""}],
                    monitor_people=[])
    assert "Người yêu cầu: NV-MOCK-2602 - Người Mẫu<br>" in mail["mail_body_html"]
    assert re.search(r"Người phụ trách AMS: giamsatmau(<br>| - [^<]*<br>)", mail["mail_body_html"])


def test_a_comment_confirmer_is_code_name_title():
    v = run(reporter="NV-MOCK-2603",
            comments=[comment("NV-MOCK-2602", "Đồng ý, cf", name="Phó Phòng Mẫu")])
    assert v["ib_decide"]["rows_derived"][0]["outcome"] == "card"
    body = _mail(v)["mail_body_html"]
    assert re.search(r"<br>\nNgười confirm: NV-MOCK-2602 - Phó Phòng Mẫu - [^<+]+<br>", body)  # #3133


def test_an_image_confirm_is_named_and_attached():
    v = run(reporter="NV-MOCK-2603", images={"confirm.png": "Re: xuất data — Đồng ý, A."})
    mail = _mail(v)
    assert "<br>\nNgười confirm: Ảnh xác nhận đính kèm<br>" in mail["mail_body_html"]  # #3133
    assert "confirm.png" in [a["filename"] for a in mail["mail_attachments"]]
    assert "confirm.png" in mail["attachment_names"]


def test_purpose_and_period_come_from_the_hand_off_else_see_the_ticket():
    body = _mail(run(reporter="NV-MOCK-2602"))["mail_body_html"]
    assert "Mục đích: " in body and "Thời gian lấy data: " in body
    empty = _mail_of(purpose="", purpose_found=None, period="", period_found=None)
    assert "Mục đích: (xem ticket)<br>" in empty["mail_body_html"]
    assert "Thời gian lấy data: (xem ticket)<br>" in empty["mail_body_html"]
    found = _mail_of(purpose="", purpose_found="Đối soát", period="", period_found="T10/2026")
    assert "Mục đích: Đối soát<br>" in found["mail_body_html"]
    assert "Thời gian lấy data: T10/2026<br>" in found["mail_body_html"]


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
    assert chains["version"] == "1.4.0"  # #3045: row SR-20.1 + agree_* columns; #3133 one-line confirm
    for row in chains["rows"]:
        assert row["mail_body_template"].startswith("Dear anh,\n")
        # #3045: SR-20.1 (key phần mềm) has no purpose / period / template — the same layout otherwise
        w7 = row["use_case"] != "SR-20.1"
        for var in ("{requester}", "{confirm_block}", "{ams_owner}", "{export_rule}", "{issue_link}") + (
                ("{export_purpose}", "{export_period}", "{template_table}") if w7 else ()):
            assert var in row["mail_body_template"], var
        assert row["mail_to"] == row["mail_cc"] == []
    mail = _mail(run(reporter="NV-MOCK-2602"))
    assert mail["bad_vars"] == [] and mail["mail_state"] == "ready"
