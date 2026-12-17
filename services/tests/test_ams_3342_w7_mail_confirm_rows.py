"""#3342 (owner 2026-12-17, spec ams-sr-data-export R-4 amended) — W7 SR-06.1 / 07.1 / 08.1 approval mail.

* (A) no confirm needed (``need`` none-bod / none-title) ⇒ the mail body has no «Người confirm» line at
  all; generic rule in ib_mail: a template line whose every placeholder resolves to empty is dropped
  (lead text included). The reason stays on the Monitor card (``approval_summary``).
* (B) the «Template» table of the mail shows up to 50 data rows (first rows with a value) of the FIRST
  template file, not masked, HTML-escaped like the header; a typed template stays header-only; the
  card stays short. ``read_ref`` header ``sample_rows`` (0..50, more ⇒ refused) and
  ``ref_table_header@1.1.0`` carry the rows.

Runs the REAL finished steps through ``test_ams_2613_w7_flow.run``. Synthetic, PII-free data.
"""
from __future__ import annotations

import asyncio
import io

import pytest

from services.tests.test_ams_2613_w7_flow import PACKS, WFS, _derive, _steps, _wf, run
from services.tests.test_ams_3316_w7_pii_review_mail_title import PHO_PHONG, SHEET, STAFF, BOD
from services.tests.test_ams_3316_w7_pii_review_mail_title import _decide_with, _resolve

BODY = ("Dear anh/chị,\n\n- **Người yêu cầu:** {requester}\n    + **Người confirm:** {confirm_block}\n"
        "- Mục đích: {export_purpose}\n\nTemplate:\n{template_table}\n\nEm cảm ơn,")
COLS = ["Mã cửa hàng", "Tháng", "Doanh thu"]

def _mail(wf: str, v: dict) -> dict:
    step = _steps(wf)["ib_mail"]
    return _derive(step, _resolve(step, v))

def _redo(wf: str, v: dict, review: str | None = None) -> dict:
    """ib_template → ib_decide → ib_mail again on the edited blackboard."""
    steps = _steps(wf)
    v["ib_template"] = {"rows_derived": [_derive(steps["ib_template"], _resolve(steps["ib_template"], v))]}
    v["ib_decide"] = {"rows_derived": [_decide_with(wf, v, review)]}
    return _mail(wf, v)

# ── (A) ─────────────────────────────────────────────────────────────────────
def test_none_title_drops_the_confirm_line_and_the_card_keeps_the_reason():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=PHO_PHONG, body_template=BODY)
    m = _redo("wf_ams_sr_08_1", v, "disagree")
    assert v["ib_decide"]["rows_derived"][0]["need"] == "none-title"
    assert "Người confirm" not in m["body_text"] and "Người confirm" not in m["mail_body_html"]
    assert "AMS không đồng ý nhận định dữ liệu cá nhân của AI" not in m["body_text"]
    assert "AMS không đồng ý nhận định dữ liệu cá nhân của AI" in m["approval_summary"]
    assert "- <b>Người yêu cầu:</b>" in m["mail_body_html"] and "Mục đích" in m["body_text"]

def test_none_bod_drops_the_confirm_line_and_the_card_keeps_the_reason():
    v = run(reporter=BOD, body_template=BODY)
    m = v["ib_mail"]["rows_derived"][0]
    assert v["ib_decide"]["rows_derived"][0]["need"] == "none-bod"
    assert "Người confirm" not in m["body_text"]
    assert "Không cần confirm: Reporter là BOD." in m["approval_summary"]

def test_a_real_confirm_keeps_the_line():
    from services.tests.test_ams_2613_w7_flow import comment

    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=STAFF, body_template=BODY,
            comments=[comment(BOD, "Đồng ý xuất data.")])
    m = v["ib_mail"]["rows_derived"][0]
    assert v["ib_decide"]["rows_derived"][0]["outcome"] == "card"
    line = next(ln for ln in m["body_text"].split("\n") if "Người confirm" in ln)
    assert line.startswith("    + \x04Người confirm:\x05 ") and len(line) > len("    + \x04Người confirm:\x05 ")

def test_any_line_whose_placeholders_are_all_empty_is_dropped_others_stay():
    body = ("A {confirm_block}\nB {confirm_block}{confirm_block}\nC cố định\n"
            "D {export_purpose}\n{template_table}")
    text = run(reporter=BOD, body_template=body)["ib_mail"]["rows_derived"][0]["body_text"]
    lines = text.split("\n")
    assert not any(ln.startswith(("A", "B")) for ln in lines)
    assert "C cố định" in lines and any(ln.startswith("D ") for ln in lines)
    text = run(reporter=BOD, body_template="C\n{issue_key}")["ib_mail"]["rows_derived"][0]["body_text"]
    assert text == "C\nFADS-9001"  # a line with a value is never touched

def test_mixed_line_stays_when_one_placeholder_has_a_value():
    v = run(reporter=BOD, body_template="X {confirm_block} {export_purpose}\nY")
    assert v["ib_mail"]["rows_derived"][0]["body_text"].startswith("X ")

# ── (B) ─────────────────────────────────────────────────────────────────────
def _with_rows(wf: str, files: dict[str, list], **kw) -> dict:
    """run() then give each sheet header item its first file's rows (read_ref header shape)."""
    v = run(wf, sheets={n: COLS for n in files}, **kw)
    for item, (name, rows) in zip(v["ib_sheet_header"]["items"], files.items()):
        item["header"]["files"] = [{"name": name, "columns": COLS, "rows": rows}]
    return v

def test_the_first_50_rows_of_the_first_file_are_in_the_table_escaped():
    rows = [[f"CH-MOCK-{i:02d}", "10/2026", str(i)] for i in range(60)]
    rows[3] = ["<b>&", "10/2026", "x"]
    v = _with_rows("wf_ams_sr_06_1", {"mau.xlsx": rows, "khac.xlsx": [["ZZ-OTHER", "1", "2"]]},
                   reporter=BOD)
    m = _redo("wf_ams_sr_06_1", v)
    html = m["table_html"]
    assert html.count("<tr>") == 51 and "ZZ-OTHER" not in html
    assert "<td>&lt;b&gt;&amp;</td>" in html and "<b>&" not in html
    assert "<td>CH-MOCK-49</td>" in html and "CH-MOCK-50" not in html
    assert "CH-MOCK-00" not in m["approval_summary"]
    assert "CH-MOCK-00" not in v["ib_template"]["rows_derived"][0]["pii_card_text"]

def test_template_rows_follow_the_union_columns_of_the_first_file():
    v = _with_rows("wf_ams_sr_07_1", {"mau.xlsx": [["A1", "B1", "C1"]]}, reporter=BOD)
    m = _redo("wf_ams_sr_07_1", v)
    assert "<tr><td>A1</td><td>B1</td><td>C1</td></tr>" in m["table_html"]

def test_a_typed_template_is_header_only():
    desc = "Mục đích: báo cáo (mẫu).\nCác cột gồm như sau:\n- Mã đơn hàng\n- Doanh thu"
    v = run(sheets={}, description=desc, reporter=BOD)
    m = v["ib_mail"]["rows_derived"][0]
    assert m["table_html"].count("<tr>") == 1 and "<td>" not in m["table_html"]

def test_the_header_step_reads_the_rows_version():
    for wf in WFS:
        h = _steps(wf)["ib_sheet_header"]
        assert h["skill_ref"] == {"skill_id": "ref_table_header", "version": "1.1.0"}

def test_versions_go_above_ci():
    assert [_wf(w)["version"] for w in WFS] == ["5.8.0", "4.9.0", "4.9.0"]

# ── read_ref sample_rows ────────────────────────────────────────────────────
def _xlsx(rows: list[list]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    for row in rows:
        book.active.append(row)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()

def _op(data, **params):
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.read_ref import execute
    from services.runtime.specs.expr_engine import ExprEngine

    return asyncio.run(execute({"content_kind": "header", **params}, data,
                               OpContext(expr=ExprEngine(), extra={})))

def test_read_ref_default_has_no_rows():
    got = _op([{"text": "a,b\n1,2\n", "filename": "t.csv"}])
    assert "rows" not in got["files"][0]

@pytest.mark.parametrize("n", [51, -1, True, "5"])
def test_read_ref_sample_rows_over_the_ceiling_is_refused(n):
    from services.runtime.operation_errors import OperationError

    with pytest.raises(OperationError, match="sample_rows"):
        _op([{"text": "a,b\n1,2\n", "filename": "t.csv"}], sample_rows=n)

def test_read_ref_first_non_empty_rows_as_display_text(monkeypatch):
    import datetime as dt

    from services.runtime.operations import read_ref

    body = [["Mã", "Ngày", "Số", "Ghi chú"]]
    for i in range(60):
        body.append([f"M{i}", dt.datetime(2026, 10, 1), 12.0, None])
        if i % 10 == 4:  # blank rows interleaved (occasional, as in a real template)
            body += [[None, None, None, None], [None, None, None, None]]
    monkeypatch.setattr("services.runtime.object_refs.read_ref_bytes",
                        lambda *a, **k: _xlsx(body))
    got = read_ref.read_header([{"ref": "minio://mock/tenants/t/x/mau.xlsx"}],
                               {"sample_rows": 50}, {})
    rows = got["files"][0]["rows"]
    assert len(rows) == 50 and rows[0] == ["M0", "01/10/2026", "12", ""]
    assert rows[49][0] == "M49"

def test_read_ref_cells_are_capped():
    from services.runtime.operations.read_ref import SAMPLE_CELL_CHARS

    got = _op([{"text": "a,b\n" + "x" * 500 + ",1\n", "filename": "t.csv"}], sample_rows=5)
    assert got["files"][0]["rows"] == [["x" * SAMPLE_CELL_CHARS, "1"]]

def test_every_ref_table_header_version_passes_its_contract_trial():
    import json

    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    lib = json.loads((PACKS / "library-table.json").read_text("utf-8"))
    assert lib["pack_version"] == "1.34.0"
    entries = [e for e in lib["skills"] if e["skill_id"] == "ref_table_header"]
    assert sorted(e["version"] for e in entries) == ["1.0.0", "1.1.0"]
    for e in entries:
        assert trial(mock, e) == gate_signature(e["spec"]), e["version"]
    new = next(e for e in entries if e["version"] == "1.1.0")
    assert new["spec"]["operations"][0]["params"]["sample_rows"] == 50
