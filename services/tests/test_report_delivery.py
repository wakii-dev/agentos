from __future__ import annotations

import asyncio
from io import BytesIO

import pandas as pd
import pytest
from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.report_delivery import (
    normalize_deliverables,
    supported_format_options,
    supported_formats,
)
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.run_skill_spec_exec import _materialize_report_artifacts


def _run(params: dict, data):
    return asyncio.run(report.execute(params, data, OpContext(expr=ExprEngine())))


def _envelope(statuses: dict[str, str] | None = None) -> dict:
    statuses = statuses or {"full_name": "verified", "date": "empty", "issuer": "unverified"}
    values = {"full_name": "Nguyễn Văn A", "date": None, "issuer": None}
    evidence = {
        name: {"status": status, "offered_value": "SECRET" if status == "unverified" else None}
        for name, status in statuses.items()
    }
    return {
        "content_kind": "structured_data",
        "fields": [
            {"name": "full_name", "label": "Họ tên", "type": "string"},
            {"name": "date", "label": "Ngày ký", "type": "date"},
            {"name": "issuer", "label": "Cơ quan", "type": "string"},
        ],
        "data": values,
        "evidence": evidence,
        "validation": {"outcome": "partial", "unverified_fields": ["issuer"]},
    }


def test_capability_registry_is_public_and_normalizes_filename_extension():
    assert supported_formats() == ("text", "pdf", "md", "txt", "xlsx", "docx", "csv", "png", "attachment")
    assert {item["format"] for item in supported_format_options("vi")} == set(supported_formats())
    request = normalize_deliverables({"deliverables": [
        {"channel": "download", "format": "docx", "filename": "bao-cao.pdf"}
    ]})[0]
    assert request.filename == "bao-cao.docx"


@pytest.mark.parametrize("filename", ["../report.pdf", "folder/report.pdf", ".hidden"])
def test_download_filename_is_path_safe(filename: str):
    with pytest.raises(ValueError):
        normalize_deliverables({"deliverables": [
            {"channel": "download", "format": "pdf", "filename": filename}
        ]})


def test_unsupported_format_is_fail_loud_with_registry_list():
    with pytest.raises(ValueError, match="supported: text, pdf, md, txt, xlsx, docx, csv, png, attachment"):
        normalize_deliverables({"deliverables": [{"channel": "download", "format": "pages"}]})


def test_duplicate_download_names_are_rejected_before_object_store_overwrite():
    with pytest.raises(ValueError, match="duplicate report download filename"):
        normalize_deliverables({"deliverables": [
            {"channel": "download", "format": "pdf", "filename": "report.pdf"},
            {"channel": "download", "format": "pdf", "filename": "report.pdf"},
        ]})


def test_extraction_text_vi_keeps_order_empty_placeholder_and_no_evidence_leak():
    artifact = _run({"deliverables": [{"channel": "inline", "format": "text"}]}, _envelope())
    assert artifact.text == (
        "Dữ liệu xác định được từ thông tin bạn cung cấp:\n"
        "Họ tên: Nguyễn Văn A\n"
        "Ngày ký: Chưa tìm thấy giá trị phù hợp\n\n"
        "Các trường Cơ quan chưa trích xuất được thông tin đáng tin cậy."
    )
    assert "SECRET" not in artifact.text
    assert artifact.public_dict()["deliverables"][0]["text"] == artifact.text


def test_all_unverified_uses_only_locale_sentence():
    statuses = {"full_name": "unverified", "date": "unverified", "issuer": "unverified"}
    artifact = _run({"language": "en", "deliverables": [
        {"channel": "inline", "format": "text"}
    ]}, _envelope(statuses))
    assert artifact.text == "No reliable information could be extracted from the information you provided."
    assert "Họ tên" not in artifact.text


def test_extraction_requires_user_label_instead_of_inventing_one():
    envelope = _envelope()
    envelope["fields"][0].pop("label")
    with pytest.raises(OperationError, match="requires a display label"):
        _run({"deliverables": [{"channel": "inline", "format": "text"}]}, envelope)


def test_json_array_resolves_independently_of_xlsx_output():
    artifact = _run({"deliverables": [
        {"channel": "download", "format": "xlsx", "filename": "items.xlsx"}
    ]}, [{"name": "A", "amount": 1}, {"name": "B", "amount": 2}])
    delivery = artifact.deliveries[0]
    workbook = load_workbook(BytesIO(delivery.content), read_only=True)
    assert list(workbook.active.values) == [("name", "amount"), ("A", 1), ("B", 2)]


def test_legacy_format_axis_normalizes_non_table_renderer_for_dataframe():
    artifact = _run({"format": "txt", "filename": "items.txt"}, pd.DataFrame({"name": ["A"]}))
    assert artifact.format == "bundle"
    assert artifact.deliveries[0].format == "txt"
    assert b"A" in artifact.deliveries[0].content


def test_multi_delivery_md_txt_xlsx_docx_are_rendered_from_same_model():
    artifact = _run({"deliverables": [
        {"channel": "inline", "format": "md"},
        {"channel": "download", "format": "txt", "filename": "report.txt"},
        {"channel": "download", "format": "xlsx", "filename": "report.xlsx"},
        {"channel": "download", "format": "docx", "filename": "report.docx"},
    ]}, _envelope())
    deliveries = {item.format: item for item in artifact.deliveries}
    assert deliveries["md"].text.startswith("# Dữ liệu xác định được")
    assert deliveries["txt"].content.decode().startswith("Dữ liệu xác định được")
    workbook = load_workbook(BytesIO(deliveries["xlsx"].content), read_only=True)
    assert next(workbook.active.values) == ("Họ tên", "Ngày ký", "Cơ quan")
    document = Document(BytesIO(deliveries["docx"].content))
    assert document.paragraphs[0].text.startswith("Dữ liệu xác định được")


def test_pdf_embeds_unicode_font_and_preserves_vietnamese_text():
    artifact = _run({"deliverables": [
        {"channel": "download", "format": "pdf", "filename": "report.pdf"}
    ]}, _envelope())
    delivery = artifact.deliveries[0]
    assert delivery.content.startswith(b"%PDF-")
    extracted = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(delivery.content)).pages)
    assert "Họ tên: Nguyễn Văn A" in extracted
    assert "Chưa tìm thấy giá trị phù hợp" in extracted


def test_pdf_escapes_dynamic_paragraph_markup():
    envelope = _envelope()
    envelope["data"]["full_name"] = "A & B <C>"
    artifact = _run({"deliverables": [
        {"channel": "download", "format": "pdf", "filename": "report.pdf"}
    ]}, envelope)
    extracted = "\n".join(
        page.extract_text() or "" for page in PdfReader(BytesIO(artifact.deliveries[0].content)).pages
    )
    assert "A & B <C>" in extracted


def test_extraction_xlsx_never_serializes_unverified_value_and_localizes_empty():
    envelope = _envelope()
    envelope["data"]["issuer"] = "MUST_NOT_LEAK"
    artifact = _run({"language": "en", "deliverables": [
        {"channel": "download", "format": "xlsx", "filename": "report.xlsx"}
    ]}, envelope)
    rows = list(load_workbook(BytesIO(artifact.deliveries[0].content), read_only=True).active.values)
    assert rows[1] == ("Nguyễn Văn A", "No suitable value was found", None)
    assert "MUST_NOT_LEAK" not in repr(rows)


def test_extraction_tabular_neutralizes_formula_injection_xlsx_and_csv():
    # OWASP CSV Injection: a verified string that starts with '=' is attacker-controlled
    # active content (the source document/URL is untrusted; grounding only proves the
    # string exists in the source, not that it is safe). It MUST be written as literal
    # text ('=…), never as a live formula, for both xlsx and csv. RED if the guard is
    # removed (the cell would come back as a bare "=1+1").
    envelope = _envelope()
    envelope["data"]["full_name"] = "=1+1"
    artifact = _run({"deliverables": [
        {"channel": "download", "format": "xlsx", "filename": "r.xlsx"},
        {"channel": "download", "format": "csv", "filename": "r.csv"},
    ]}, envelope)
    deliveries = {item.format: item for item in artifact.deliveries}
    xlsx_rows = list(load_workbook(BytesIO(deliveries["xlsx"].content), read_only=True).active.values)
    assert xlsx_rows[1][0] == "'=1+1"
    csv_text = deliveries["csv"].content.decode("utf-8-sig")
    assert "'=1+1" in csv_text
    assert not any(line.split(",")[0] == "=1+1" for line in csv_text.splitlines())


def test_table_json_export_also_neutralizes_formula_injection():
    # The same guard covers table/json cells (not just extraction verified values).
    artifact = _run({"deliverables": [
        {"channel": "download", "format": "csv", "filename": "t.csv"}
    ]}, [{"note": "@SUM(1+1)*cmd", "amount": 5}])
    csv_text = artifact.deliveries[0].content.decode("utf-8-sig")
    assert "'@SUM(1+1)*cmd" in csv_text
    assert "5" in csv_text  # numeric cell is not a vector — left untouched


def test_legacy_dataframe_report_contract_is_unchanged():
    frame = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
    artifact = _run({"format": "csv", "filename": "r.csv", "columns": ["a"]}, frame)
    assert artifact.format == "csv"
    assert artifact.filename == "r.csv"
    assert artifact.frame.equals(pd.DataFrame({"a": [1, 2]}))
    assert artifact.deliveries == ()


def test_bundle_materializer_uploads_downloads_and_keeps_inline_in_public_output(monkeypatch):
    artifact = _run({"deliverables": [
        {"channel": "inline", "format": "text"},
        {"channel": "download", "format": "txt", "filename": "result.txt"},
    ]}, _envelope())
    uploaded = []
    monkeypatch.setattr(
        "services.runtime.report_delivery.materialize.upload_rendered_content",
        lambda content, *, key, media_type: uploaded.append((content, key, media_type)) or len(content),
    )

    class Store:
        def __init__(self):
            self.items = []

        def add_artifact(self, *args, **kwargs):
            self.items.append((args, kwargs))

    store = Store()
    written = _materialize_report_artifacts(
        {"report": artifact}, run_id="run-1", step_id="skill-1", store=store
    )
    assert written == ["result.txt"]
    assert uploaded[0][1] == "runs/run-1/skill-1/result.txt"
    assert store.items[0][1]["content_type"] == "text/plain; charset=utf-8"
    assert artifact.public_dict()["text"].startswith("Dữ liệu xác định được")


def _binary_ref(filename: str = "voice.mp3") -> dict:
    return {
        "content_kind": "binary", "artifact_id": 17,
        "uri": "tenants/t1/runs/source/voice.mp3",
        "minio_key": "tenants/t1/runs/source/voice.mp3",
        "filename": filename, "content_type": "audio/mpeg", "size_bytes": 321,
    }


def test_binary_report_creates_attachment_without_rendering(monkeypatch):
    monkeypatch.setattr(
        "services.runtime.operations.report.resolve_report_input",
        lambda _data: pytest.fail("binary input must bypass canonical rendering"),
    )
    artifact = _run({"deliverables": [{
        "channel": "download", "format": "attachment", "filename": "meeting.mp3",
    }]}, _binary_ref())
    delivery = artifact.deliveries[0]
    assert delivery.filename == "meeting.mp3"
    assert delivery.media_type == "audio/mpeg"
    assert not hasattr(delivery, "content")


@pytest.mark.parametrize("filename", ["meeting.pdf", "../meeting.mp3", ".mp3"])
def test_binary_report_rejects_suffix_changes_and_unsafe_names(filename):
    with pytest.raises(OperationError):
        _run({"deliverables": [{
            "channel": "download", "format": "attachment", "filename": filename,
        }]}, _binary_ref())


def test_binary_report_rejects_multiple_deliverables():
    with pytest.raises(OperationError, match="exactly one"):
        _run({"deliverables": [
            {"channel": "download", "format": "attachment", "filename": "a.mp3"},
            {"channel": "download", "format": "attachment", "filename": "b.mp3"},
        ]}, _binary_ref())


def test_attachment_materializer_registers_existing_object_by_reference(monkeypatch):
    artifact = _run({"deliverables": [{
        "channel": "download", "format": "attachment", "filename": "meeting.mp3",
    }]}, _binary_ref())

    class Store:
        def __init__(self):
            self.items = []

        def get_artifact(self, artifact_id):
            assert artifact_id == 17
            return {"path": "tenants/t1/runs/source/voice.mp3"}

        def add_artifact(self, *args, **kwargs):
            self.items.append((args, kwargs))

    store = Store()
    monkeypatch.setattr(
        "services.runtime.report_delivery.materialize.upload_rendered_content",
        lambda *_args, **_kwargs: pytest.fail("attachment must not be uploaded"),
    )
    written = _materialize_report_artifacts(
        {"report": artifact}, run_id="run-1", step_id="skill-1", store=store
    )
    assert written == ["meeting.mp3"]
    assert store.items == [(('run-1', 'meeting.mp3', 'tenants/t1/runs/source/voice.mp3'), {
        'content_type': 'audio/mpeg', 'size_bytes': 321,
    })]


def test_attachment_materializer_rejects_mismatched_artifact_reference():
    artifact = _run({"deliverables": [{
        "channel": "download", "format": "attachment", "filename": "meeting.mp3",
    }]}, _binary_ref())

    class Store:
        def get_artifact(self, artifact_id):
            assert artifact_id == 17
            return {"path": "tenants/t1/runs/source/different.mp3"}

    with pytest.raises(ValueError, match="does not match"):
        _materialize_report_artifacts(
            {"report": artifact}, run_id="run-1", step_id="skill-1", store=Store()
        )
