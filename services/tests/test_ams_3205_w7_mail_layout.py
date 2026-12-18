"""#3205 (B 2026-12-15, spec ams-sr-data-export R-42..R-45, AD-62..AD-64) — W7 approval mail layout.

* R-42: ``**x**`` in the TEMPLATE text renders ``<b>x</b>``; a ticket value is never turned
  into markup (``**`` stays literal, ``<b>`` is escaped); the subject drops ``**``.
* R-43: requester / comment confirmer / AMS owner = ``name - email - title`` (no code; empty
  parts dropped; BOD in the title slot). Email = the Inside work email (aegis!551); the AMS
  owner falls back to the Monitor's email on the ticket. No ``account@fpt.com`` is built.
* R-44: the ticket link shows the full URL.
* R-45: the SR-06.1 / 07.1 / 08.1 rows carry B's layout; only known variables.

Offline, helpers of ``test_ams_2613_w7_flow``; use cases are fixtures only. Red when reverted: each.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2613_w7_flow import _mail_of, _pack, _steps, comment, run

WFS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
UC = {"wf_ams_sr_06_1": "SR-06.1", "wf_ams_sr_07_1": "SR-07.1", "wf_ams_sr_08_1": "SR-08.1"}
SUBJECT = {"SR-06.1": "ICT", "SR-07.1": "VAC", "SR-08.1": "THUỐC"}
BODY_LABEL = {"SR-06.1": "ICT", "SR-07.1": "VAC", "SR-08.1": "Thuốc"}
NBSP4 = "&nbsp;" * 4


def _mail(v: dict) -> dict:
    return v["ib_mail"]["rows_derived"][0]


def _rows() -> dict[str, dict]:
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    return {r["use_case"]: r for r in chains["rows"]}


# ── R-45: seed rows ─────────────────────────────────────────────────────────

def test_the_three_rows_carry_the_new_subject_and_body():
    rows = _rows()
    for uc, label in SUBJECT.items():
        row = rows[uc]
        assert row["mail_subject_template"] == (
            f"[Request - Data - {label}] Hỗ trợ xuất data {{ticket_title_short}} - {{period_text}}")  # #3318
        body = row["mail_body_template"]
        assert body.startswith("Dear anh/chị,\n\n- Nhờ anh xem xét và confirm giúp em yêu cầu "
                               f"xuất data {BODY_LABEL[uc]} sau:\n")
        lines = ["    + **Người yêu cầu:** {requester}", "    + **Người confirm:** {confirm_block}",
                 "- **Mục đích:** {export_purpose}", "- **Rule lấy:**",
                 "    + Thời gian: {export_period}", "    + {export_rule}", "- **Template:**",
                 "{template_table}", "AMS phụ trách: {ams_owner}", "Ticket: {issue_link}",
                 "Em cảm ơn anh,"]
        at = [body.index(line) for line in lines]
        assert at == sorted(at), uc
        assert "{summary}" not in row["mail_subject_template"]


def test_the_sr_20_1_row_is_untouched():
    row = _rows()["SR-20.1"]
    assert row["mail_body_template"].startswith("Dear anh,\n")
    assert "**" not in row["mail_body_template"]


@pytest.mark.parametrize("wf_id", WFS)
def test_the_new_rows_use_known_variables_only(wf_id):
    mail = _mail(run(wf_id, reporter="NV-MOCK-2602"))
    assert mail["bad_vars"] == [] and mail["mail_state"] == "ready"


# ── R-42: bold from the template only ───────────────────────────────────────

@pytest.mark.parametrize("wf_id", WFS)
def test_template_stars_become_bold_and_the_subject_is_plain(wf_id):
    mail = _mail(run(wf_id, reporter="NV-MOCK-2602"))
    body = mail["mail_body_html"]
    for label in ("Người yêu cầu:", "Người confirm:", "Mục đích:", "Rule lấy:", "Template:"):
        assert f"<b>{label}</b>" in body, label
    assert "**" not in body and "**" not in mail["mail_subject"]
    assert mail["mail_subject"] == (f"[Request - Data - {SUBJECT[UC[wf_id]]}] Hỗ trợ xuất data "
                                    "Báo cáo doanh thu (mẫu) - tháng 10/2026")


def test_stars_and_tags_in_a_ticket_value_stay_text():
    mail = _mail_of(purpose="Xem **gấp** <b>ngay</b>")
    body = mail["mail_body_html"]
    assert "<b>Mục đích:</b> Xem **gấp** &lt;b&gt;ngay&lt;/b&gt;<br>" in body
    assert "<b>gấp</b>" not in body and "<b>ngay</b>" not in body


def test_placeholder_chars_in_a_ticket_value_cannot_open_a_bold():
    mail = _mail_of(purpose="A\x04B\x05C")
    body = mail["mail_body_html"]
    assert "<b>Mục đích:</b> ABC<br>" in body
    assert body.count("<b>") == body.count("</b>")


def test_a_lone_star_pair_with_a_newline_is_not_bold():
    mail = _mail_of(chains={"mail_body_template": "**A\nB** {requester}"})
    assert "<b>" not in mail["mail_body_html"]


def test_indentation_shows_as_non_breaking_spaces():
    body = _mail(run(reporter="NV-MOCK-2602"))["mail_body_html"]
    assert f"<br>\n{NBSP4}+ <b>Người yêu cầu:</b> " in body
    assert f"<br>\n{NBSP4}+ Thời gian: " in body
    assert not re.search(r"<br>\n +\S", body)


# ── R-43: name - email - title ──────────────────────────────────────────────

@pytest.mark.parametrize("wf_id", WFS)
def test_requester_is_name_email_title_without_code(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2602")
    rep = {p["code"]: p for p in v["ib_titles"]["rows_derived"][0]["ranked"]}["NV-MOCK-2602"]
    assert rep["email"] == "nv-mock-2602@mock.example"
    mail = _mail(v)
    assert mail["requester_line"] == f"{rep['name']} - {rep['email']} - {rep['title']}"
    assert "NV-MOCK-2602 - " not in mail["mail_body_html"]


@pytest.mark.parametrize("wf_id", WFS)
def test_a_comment_confirmer_is_name_email_title(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2603",
            comments=[comment("NV-MOCK-2602", "Đồng ý, cf", name="Phó Phòng Mẫu")])
    title = {p["code"]: p for p in v["ib_titles"]["rows_derived"][0]["ranked"]}["NV-MOCK-2602"]
    mail = _mail(v)
    assert mail["confirm_block"] == f"Phó Phòng Mẫu - nv-mock-2602@mock.example - {title['title']}"
    assert (f"+ <b>Người confirm:</b> Phó Phòng Mẫu - nv-mock-2602@mock.example - {title['title']}<br>"
            in mail["mail_body_html"])


def test_no_inside_email_leaves_the_email_out_and_builds_none():
    mail = _mail_of(people=[{"code": "NV-MOCK-2602", "name": "Người Mẫu", "title": "Trưởng phòng"}],
                    monitor_people=[])
    assert mail["requester_line"] == "Người Mẫu - Trưởng phòng"
    assert "@fpt.com" not in mail["mail_body_html"]


def test_a_bod_confirmer_keeps_bod_in_the_title_slot():
    mail = _mail_of(confirmer={"account": "NV-MOCK-2692", "name": "Người Mẫu 2692"},
                    people=[{"code": "NV-MOCK-2692", "name": "Người Mẫu 2692",
                             "email": "nv-mock-2692@mock.example", "title": "Giám đốc"}],
                    bod_accounts=["NV-MOCK-2692"], confirm_image=None)
    assert mail["confirm_block"] == "Người Mẫu 2692 - nv-mock-2692@mock.example - BOD"


def test_the_ams_owner_uses_the_inside_email_first():
    mail = _mail_of(monitor_people=[{"code": "giamsatmau", "name": "Giám Sát Mẫu",
                                     "email": "gsm@mock.example", "title": "Chuyên viên AMS"}],
                    monitor_email="other@mock.example")
    assert mail["ams_line"] == "Giám Sát Mẫu - gsm@mock.example - Chuyên viên AMS"


def test_the_ams_owner_falls_back_to_the_ticket_monitor_email():
    mail = _mail_of(monitor_people=[{"code": "giamsatmau", "name": "Giám Sát Mẫu", "email": "",
                                     "title": "Chuyên viên AMS"}],
                    monitor_email="giamsatmau@mock.example")
    assert mail["ams_line"] == "Giám Sát Mẫu - giamsatmau@mock.example - Chuyên viên AMS"
    assert "AMS phụ trách: Giám Sát Mẫu - giamsatmau@mock.example - Chuyên viên AMS<br>" in mail[
        "mail_body_html"]


def test_ib_mail_reads_the_monitor_email_and_ib_titles_carries_email():
    step = _steps("wf_ams_sr_06_1")["ib_mail"]
    assert step["inputs"]["rows"][0]["monitor_email"] == "${ib_ticket.monitor_email?}"
    titles = {d["as"]: d["expr"] for d in _steps("wf_ams_sr_06_1")["ib_titles"]["params"][
        "derivations"]}
    assert "'email': cell_text(map_value('email', p['row'], ''))" in titles["titled"]
    assert "'email': t['email']" in titles["ranked"] and "'email': t['email']" in titles[
        "monitor_titles"]


# ── R-44: full URL ──────────────────────────────────────────────────────────

def test_the_ticket_link_shows_the_full_url():
    mail = _mail_of(self="https://jira.mock.test/rest/api/2/issue/10001")
    url = "https://jira.mock.test/browse/FADS-9001"
    assert f'Ticket: <a href="{url}">{url}</a><br>' in mail["mail_body_html"]


def test_without_a_jira_host_the_link_falls_back_to_the_key():
    mail = _mail_of(self="")
    assert "Ticket: FADS-9001<br>" in mail["mail_body_html"] and "<a " not in mail["mail_body_html"]
