"""Word ``{{field}}`` template fill (spec hr-16-work-assignment-decision G-1 / G-4, T-2).

Synthetic documents are built here with ``zipfile`` (split runs, headers, DTD, macro); the real
form fixture is ``workflow_golden/files/qdpc-tttc-marked-template.docx``.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.report_delivery import template_docx_marker as dm
from services.runtime.report_delivery import template_store
from services.runtime.report_delivery.capabilities import (
    DeliveryRequest,
    normalize_deliverables,
)
from services.runtime.report_delivery.contracts import CanonicalReport
from services.runtime.report_delivery.renderers import render_delivery
from services.runtime.report_delivery.template_docx_marker import fill_docx_marker

FIXTURE = (Path(__file__).parent / "fixtures" / "workflow_golden" / "files"
           / "qdpc-tttc-marked-template.docx")
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
HL = '<w:rPr><w:b/><w:highlight w:val="yellow"/></w:rPr>'


def _run(text: str, props: str = "") -> str:
    return f'<w:r>{props}<w:t xml:space="preserve">{text}</w:t></w:r>'


def _para(*runs: str) -> str:
    return "<w:p>" + "".join(runs) + "</w:p>"


def _cell(*paras: str) -> str:
    return "<w:tc>" + "".join(paras) + "</w:tc>"


def _row(*cells: str) -> str:
    return "<w:tr>" + "".join(cells) + "</w:tr>"


def _docx(body: str, extra: dict[str, bytes] | None = None, doc_prefix: str = "") -> bytes:
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>{doc_prefix}'
                f"<w:document {W}><w:body>{body}</w:body></w:document>")
    parts = {"[Content_Types].xml": b"<Types/>", "word/document.xml": document.encode(),
             "word/styles.xml": b"<styles>keep</styles>", **(extra or {})}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return out.getvalue()


def _body(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return archive.read("word/document.xml").decode()


def _texts(content: bytes) -> list[str]:
    root = _body(content)
    return ["".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in
            re.findall(r"<w:p>.*?</w:p>|<w:p .*?</w:p>", root, flags=re.S)]


def _form() -> bytes:
    return _docx(
        _para(_run("Ngày "), _run("{{ngay}}", HL), _run(" tại {{dia_diem}}"))
        + "<w:tbl>"
        + _row(_cell(_para(_run("Họ tên"))), _cell(_para(_run("Việc"))))
        + _row(_cell(_para(_run("{{ho_ten}}", HL))), _cell(_para(_run("{{viec}}", HL))))
        + "</w:tbl>"
    )


def _frame(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["ngay", "dia_diem", "ho_ten", "viec"])


# ── fill ─────────────────────────────────────────────────────────────────────────

def test_scalars_and_repeating_row_filled_in_order():
    out = fill_docx_marker(_frame([("01/11/2026", "Q1", "An", "Thu ngân"),
                                   ("01/11/2026", "Q1", "Bình", "Kế toán")]), _form())
    text = _texts(out.content)
    assert "Ngày 01/11/2026 tại Q1" in text
    assert text.count("An") == 1 and text.count("Bình") == 1
    assert text.index("An") < text.index("Bình")
    assert out.rows == 2
    assert "{{" not in _body(out.content) and "highlight" not in _body(out.content)


def test_zero_records_removes_repeating_row():
    out = fill_docx_marker(_frame([]), _form())
    body = _body(out.content)
    assert body.count("<w:tr>") == 1 and "Họ tên" in body and out.rows == 0
    assert "Ngày  tại " in _texts(out.content)
    assert len(out.warnings) == 1 and "không có dòng nào" in out.warnings[0]


def test_split_marker_over_runs_keeps_first_run_format():
    bold = "<w:rPr><w:b/></w:rPr>"
    doc = _docx(_para(_run("Số: ", ""), _run("{{n", bold), _run("am}", HL), _run("}/QĐ")))
    out = fill_docx_marker(pd.DataFrame([("2026",)], columns=["nam"]), doc)
    assert _texts(out.content) == ["Số: 2026/QĐ"]
    body = _body(out.content)
    assert "<w:b/>" in body and "highlight" not in body


def test_text_is_xml_escaped_and_control_chars_dropped():
    doc = _docx(_para(_run("{{x}}")))
    out = fill_docx_marker(pd.DataFrame([("A & <B> \x0b=cmd",)], columns=["x"]), doc)
    assert "A &amp; &lt;B&gt; =cmd" in _body(out.content)


def test_scalar_with_differing_values_is_refused_by_name():
    with pytest.raises(ValueError, match=r"\{\{ngay\}\}.*2 giá trị"):
        fill_docx_marker(_frame([("a", "Q1", "An", "x"), ("b", "Q1", "Bình", "y")]), _form())


def test_only_document_part_changes_and_order_kept():
    template = _docx(_para(_run("{{x}}")), {"word/footer1.xml": b"<f>no marker</f>"})
    out = fill_docx_marker(pd.DataFrame([("v",)], columns=["x"]), template)
    with zipfile.ZipFile(io.BytesIO(template)) as a, zipfile.ZipFile(io.BytesIO(out.content)) as b:
        assert a.namelist() == b.namelist()
        same = [n for n in a.namelist() if a.read(n) == b.read(n)]
    assert sorted(same) == sorted(n for n in a.namelist() if n != "word/document.xml")


# ── fail-loud ────────────────────────────────────────────────────────────────────

def test_marker_and_column_mismatch_names_each_field():
    frame = pd.DataFrame([("a", "b")], columns=["x", "extra"])
    with pytest.raises(ValueError) as err:
        fill_docx_marker(frame, _docx(_para(_run("{{x}} {{missing}}"))))
    assert "missing" in str(err.value) and "extra" in str(err.value)


def test_two_repeating_rows_and_malformed_marker_refused():
    two = _docx("<w:tbl>" + _row(_cell(_para(_run("{{a}}")))) + _row(_cell(_para(_run("{{b}}"))))
                + "</w:tbl>")
    with pytest.raises(ValueError, match="MỘT hàng bảng lặp"):
        fill_docx_marker(pd.DataFrame([(1, 2)], columns=["a", "b"]), two)
    with pytest.raises(ValueError, match="sai cú pháp"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]), _docx(_para(_run("{{a}} {{Bad}}"))))


def test_marker_in_header_footer_refused():
    header = f"<w:hdr {W}><w:p><w:r><w:t>{{{{h}}}}</w:t></w:r></w:p></w:hdr>".encode()
    doc = _docx(_para(_run("{{a}}")), {"word/header1.xml": header})
    with pytest.raises(ValueError, match="đầu/chân trang"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]), doc)


def test_macro_docm_and_not_a_zip_refused():
    macro = _docx(_para(_run("{{a}}")), {"word/vbaProject.bin": b"x"})
    with pytest.raises(ValueError, match="macro"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]), macro)
    with pytest.raises(ValueError, match="không phải tệp .docx"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]), b"not a zip")


def test_xxe_entity_refused():
    prefix = '<!DOCTYPE d [<!ENTITY e SYSTEM "file:///etc/passwd">]>'
    with pytest.raises(ValueError, match="XML"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]),
                         _docx(_para(_run("{{a}}&e;")), doc_prefix=prefix))


def test_zip_bomb_refused():
    bomb = _docx(_para(_run("{{a}}")), {"word/media.bin": b"\0" * (40 * 1024 * 1024)})
    with pytest.raises(ValueError, match="zip-bomb|giải nén"):
        fill_docx_marker(pd.DataFrame([(1,)], columns=["a"]), bomb)


# ── real fixture ─────────────────────────────────────────────────────────────────

def test_real_form_fixture_fills_and_keeps_other_parts():
    template = FIXTURE.read_bytes()
    assert dm.docx_marker_names(template) == sorted(
        ["nam", "ngay", "thang", "ten_dia_diem", "dia_chi", "hieu_luc", "ho_ten", "chuc_vu",
         "cong_viec"])
    frame = pd.DataFrame(
        [("2026", "07", "11", "Cửa hàng A", "1 Đường B", "01/11/2026", "Nguyễn Văn A", "TP", "Bán"),
         ("2026", "07", "11", "Cửa hàng A", "1 Đường B", "01/11/2026", "Trần Thị B", "NV", "Thu")],
        columns=["nam", "ngay", "thang", "ten_dia_diem", "dia_chi", "hieu_luc", "ho_ten",
                 "chuc_vu", "cong_viec"])
    out = fill_docx_marker(frame, template)
    body = _body(out.content)
    assert "{{" not in body and "Nguyễn Văn A" in body and "Trần Thị B" in body
    assert body.index("Nguyễn Văn A") < body.index("Trần Thị B")
    assert "Cửa hàng A" in body
    with zipfile.ZipFile(io.BytesIO(template)) as a, zipfile.ZipFile(io.BytesIO(out.content)) as b:
        assert a.namelist() == b.namelist()
        assert all(a.read(n) == b.read(n) for n in a.namelist() if n != "word/document.xml")
    empty = fill_docx_marker(frame.iloc[0:0], template)
    assert empty.rows == 0 and "{{" not in _body(empty.content)


# ── wiring: capabilities / renderers / stored templates ──────────────────────────

def _report(frame: pd.DataFrame) -> CanonicalReport:
    return CanonicalReport(kind="table", fields=(), data=None, validation={}, frame=frame)


def test_render_delivery_docx_with_marker_template():
    template = {"input": "mau", "mode": "marker"}
    request = DeliveryRequest("download", "docx", "out.docx", template=template)
    got = render_delivery(_report(_frame([("d", "Q1", "An", "x")])), request, "vi",
                          template_loader=lambda t: _form())
    assert got.format == "docx" and "An" in "".join(_texts(got.content))


def test_render_delivery_docx_without_template_unchanged():
    request = DeliveryRequest("download", "docx", "out.docx")
    got = render_delivery(_report(pd.DataFrame({"a": [1]})), request, "vi")
    assert got.content[:2] == b"PK"


def test_capabilities_accept_docx_marker_only():
    ok = normalize_deliverables({"deliverables": [{
        "channel": "download", "format": "docx", "filename": "q.docx",
        "template": {"input": "mau", "mode": "marker"}}]})
    assert ok[0].template == {"input": "mau", "mode": "marker"}
    with pytest.raises(ValueError, match="mode 'marker'"):
        normalize_deliverables({"deliverables": [{
            "channel": "download", "format": "docx", "filename": "q.docx",
            "template": {"input": "mau"}}]})
    with pytest.raises(ValueError, match="xlsx or docx"):
        normalize_deliverables({"deliverables": [{
            "channel": "download", "format": "pdf", "filename": "q.pdf",
            "template": {"input": "mau", "mode": "marker", "sheet": "s"}}]})


def test_stored_template_accepts_docx_and_fingerprints_marker_names():
    assert template_store.safe_filename("mau.docx") == "mau.docx"
    with pytest.raises(template_store.StoredTemplateError):
        template_store.safe_filename("mau.docm")
    fp = template_store.header_fingerprint(_form())
    assert fp == {"document": {"marker_names": ["dia_diem", "ho_ten", "ngay", "viec"]}}
    template_store.check_header(fp, _form(), sheet=None)
    changed = _docx(_para(_run("{{ngay}} {{moi}}")))
    with pytest.raises(template_store.TemplateChanged, match="moi"):
        template_store.check_header(fp, changed, sheet=None)
    assert dm.object_name_of("a.DOCX", "template.xlsx") == "template.docx"
    assert dm.content_type_of("a.xlsx", "x") == "x"


def test_newline_in_a_value_becomes_a_word_line_break_inside_the_cell():
    """R-22 (#2343): several job texts of one person share a cell, one per line."""
    doc = _docx(_para(_run("{{x}}", HL)))
    out = fill_docx_marker(pd.DataFrame([("Dòng 1\nDòng 2\nDòng 3",)], columns=["x"]), doc)
    body = _body(out.content)
    assert body.count("<w:br/>") == 2
    assert _texts(out.content) == ["Dòng 1Dòng 2Dòng 3"]
    assert body.index("Dòng 1") < body.index("<w:br/>") < body.index("Dòng 2") < body.rindex(
        "<w:br/>") < body.index("Dòng 3")
    assert "\n" not in re.findall(r"<w:t[^>]*>([^<]*)</w:t>", body)[0]
