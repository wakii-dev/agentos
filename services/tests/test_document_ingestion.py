from __future__ import annotations

import pytest

from services.runtime.operations import fetch as _fetch_operation  # noqa: F401
from services.runtime.content_formats import classify_content, classify_or_binary, supported_extensions
from services.runtime.document_content import is_document, materialize_document
from services.runtime.operations.base import OperationError, accepted_content_kinds
from services.runtime.specs.fetch_sources import canonical_fetch_params
from services.runtime.specs.kinds import fetch_sources
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_extractor import extract_intake
from services.runtime.ai.intake_mapper import map_intake


def test_fetch_source_schema_is_the_catalog_source_of_truth():
    assert "url" in fetch_sources()
    params = canonical_fetch_params("url", agent_id="agent", prior={"url": "https://example.com/a.pdf"})
    assert params == {"source": "url", "url": "https://example.com/a.pdf"}


@pytest.mark.parametrize("name,expected_shape,expected_id", [
    ("report.pdf", "document", "pdf"),
    ("brief.docx", "document", "docx"),
    ("page.html", "document", "html"),
    ("notes.md", "document", "markdown"),
    ("rows.csv", "table", "csv"),
])
def test_registry_classifies_supported_content(name, expected_shape, expected_id):
    descriptor = classify_content(name)
    assert (descriptor.shape, descriptor.id) == (expected_shape, expected_id)


def test_registry_sniffs_pdf_and_lists_document_extensions():
    assert classify_content(prefix=b"%PDF-1.7").id == "pdf"
    assert ".docx" in supported_extensions(shape="document")


@pytest.mark.parametrize("name", ["audio.mp3", "image.png", "blob.unknown"])
def test_passthrough_classifier_is_binary_without_weakening_ingestion(name):
    with pytest.raises(OperationError, match="unsupported content type"):
        classify_content(name)
    descriptor = classify_or_binary(name)
    assert descriptor.id == descriptor.shape == "binary"
    assert descriptor.limits.max_bytes == 512 * 1024 * 1024


def test_pptx_is_registered_as_an_opaque_slides_shape():
    """TD-0281: the KB renders decks (knowledge/slides_markdown); Part A does NOT,
    so the shape must stay out of "document" and inside OPAQUE_SHAPES — that keeps
    every generic consumer either failing loud or serving a blob, as before."""
    from services.runtime.content_formats import OPAQUE_SHAPES

    descriptor = classify_content("deck.pptx")
    assert (descriptor.id, descriptor.shape) == ("pptx", "slides")
    assert descriptor.shape in OPAQUE_SHAPES
    assert ".pptx" not in supported_extensions(shape="document")
    with pytest.raises(OperationError, match="no document materializer"):
        materialize_document(b"PK\x03\x04", format_id="pptx", filename="deck.pptx")


def test_markdown_materializes_to_explicit_document_envelope():
    result = materialize_document(b"# Title\r\n\r\nBody", format_id="markdown", filename="a.md")
    assert is_document(result)
    assert result["text"] == "# Title\n\nBody"
    assert result["metadata"]["format"] == "markdown"
    assert len(result["metadata"]["sha256"]) == 64


def test_empty_document_fails_loud():
    with pytest.raises(OperationError, match="no extractable text"):
        materialize_document(b"   ", format_id="markdown", filename="empty.md")


def test_operation_contract_is_content_aware():
    assert "document" in accepted_content_kinds("fetch")
    assert "binary" in accepted_content_kinds("fetch")
    assert accepted_content_kinds("transform") == frozenset({"table"})


@pytest.mark.parametrize("description,expected_source,expected_options", [
    (
        "Tạo một team nhận URL công khai HTTPS từ người dùng. Agent chỉ cần tải và đọc nguyên văn tài liệu.",
        "url", None,
    ),
    (
        "Tạo một team có một agent nhận tài liệu từ người dùng hoặc từ URL công khai HTTPS. "
        "Agent chỉ cần tải và đọc nguyên văn tài liệu.",
        "upload", ["upload", "url"],
    ),
])
def test_description_builds_one_document_fetch_agent(description, expected_source, expected_options):
    extracted = extract_intake(description, tenant_id="fptshop", mock=True)
    assert extracted["ok"] is True, extracted
    intake = extracted["data"]["intake"]
    input_sources = [source for source in intake["sources"] if source.get("role") == "input"]
    assert len(input_sources) == 1
    assert input_sources[0].get("source_options") == expected_options
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    built = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Document ingestion")
    assert built["ok"] is True, built
    assert len(built["definition"]["steps"]) == 1
    op = built["definition"]["steps"][0]["config"]["agent_spec"]["operations"][0]
    assert op["kind"] == "fetch"
    assert op["params"]["source"] == expected_source
    if expected_source == "url":
        spec = built["definition"]["steps"][0]["config"]["agent_spec"]
        input_name = spec["inputs"][0]["name"]
        assert spec["inputs"][0]["format"] == "uri"
        assert op["params"]["url"] == f"${{{input_name}}}"
        assert built["definition"]["inputs"][0]["name"] == input_name
