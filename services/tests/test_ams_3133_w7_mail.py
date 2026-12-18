"""#3133 (B 2026-12-14, spec ams-sr-data-export R-31 / R-32, AD-50 / AD-51) — W7 approval mail.

* R-31: «Người confirm: {confirm_block}» on ONE line in the three SR-06.1 / 07.1 / 08.1 rows of
  ``ams_data_export_chains``; ``confirm_block`` of the shared block ``ib_mail``: a comment confirmer
  ⇒ ``<code> - <name> - <title|BOD>``, an image confirm ⇒ exactly «Ảnh xác nhận đính kèm» (no file
  name), otherwise the ``confirm_line`` text; never a leading «+ ».
* R-32: no «Template lấy từ mô tả ticket» in the mail body nor the approval summary
  (``description_line`` is gone from ``ib_mail``; the template table lists the columns).

Offline, helpers of ``test_ams_2613_w7_flow``; use cases are fixtures only. Red when reverted: each.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2613_w7_flow import _mail_of, _pack, _steps, comment, run

WFS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
DESCRIPTION = "Các chỉ số cần xuất như sau:\n- Mã sản phẩm\n- Doanh số thực"

def _mail(v: dict) -> dict:
    return v["ib_mail"]["rows_derived"][0]

def test_the_three_rows_put_the_confirmer_on_the_label_line():
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    rows = {r["use_case"]: r["mail_body_template"] for r in chains["rows"]}
    for uc in ("SR-06.1", "SR-07.1", "SR-08.1"):
        assert "+ **Người confirm:** {confirm_block}\n" in rows[uc], uc  # #3205 layout
        assert "Người confirm:\n" not in rows[uc], uc

@pytest.mark.parametrize("wf_id", WFS)
def test_a_comment_confirmer_is_name_email_title_on_one_line(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2603",
            comments=[comment("NV-MOCK-2602", "Đồng ý, cf", name="Phó Phòng Mẫu")])
    mail = _mail(v)
    title = {p["code"]: p for p in v["ib_titles"]["rows_derived"][0]["ranked"]}["NV-MOCK-2602"]
    assert title["title"]
    assert mail["confirm_block"] == f"Phó Phòng Mẫu - {title['email']} - {title['title']}"  # #3205
    assert (f"<b>Người confirm:</b> Phó Phòng Mẫu - {title['email']} - {title['title']}<br>"
            in mail["mail_body_html"])
    assert not mail["confirm_block"].startswith("+ ")  # #3205: the layout's own «+ » bullets are B's

def test_a_bod_confirmer_reads_bod():
    mail = _mail_of(confirmer={"account": "NV-MOCK-2692", "name": "Người Mẫu 2692"},
                    bod_accounts=["NV-MOCK-2692"], confirm_image=None)
    assert mail["confirm_block"] == "Người Mẫu 2692 - BOD"  # #3205: no code; no Inside email here

@pytest.mark.parametrize("wf_id", WFS)
def test_an_image_confirm_is_exactly_attached_without_the_file_name(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2603", images={"confirm.png": "Re: xuất data — Đồng ý, A."})
    mail = _mail(v)
    assert mail["confirm_block"] == "Ảnh xác nhận đính kèm"
    assert "<b>Người confirm:</b> Ảnh xác nhận đính kèm<br>\n" in mail["mail_body_html"]
    assert "confirm.png" not in mail["mail_body_html"]
    assert "confirm.png" in [a["filename"] for a in mail["mail_attachments"]]  # still attached

def test_no_confirmer_no_image_is_the_confirm_line_without_a_bullet():
    mail = _mail_of(confirmer=None, confirm_image=None,
                    confirm_line="Không cần confirm: Reporter là BOD.")
    assert mail["confirm_block"] == "Không cần confirm: Reporter là BOD."
    assert ("<b>Người confirm:</b> Không cần confirm: Reporter là BOD.<br>"
            in mail["mail_body_html"])

@pytest.mark.parametrize("wf_id", WFS)
def test_a_description_template_adds_no_template_sentence(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2602", sheets={}, description=DESCRIPTION)
    assert v["ib_template"]["rows_derived"][0]["template_source"] == "description"
    mail = _mail(v)
    summary = v["ib_mail_send"]["inputs"]["mail"]["approval_summary"]
    for text in (mail["mail_body_html"], mail["body_text"], summary):
        assert "Template lấy từ mô tả ticket" not in text
    assert "<th>Mã sản phẩm</th><th>Doanh số thực</th>" in mail["mail_body_html"]

@pytest.mark.parametrize("wf_id", WFS)
def test_ib_mail_no_longer_reads_description_line(wf_id):
    step = _steps(wf_id)["ib_mail"]
    assert "description_line" not in step["inputs"]["rows"][0]
    assert all("description_line" not in d["expr"] for d in step["params"]["derivations"])
