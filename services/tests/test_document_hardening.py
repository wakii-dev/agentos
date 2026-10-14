"""Hardening tests for document ingestion (fetch-document-text-source, Part A fixes).

Covers the guards added while closing review findings F1–F5 so each is a RED-when-removed
detector, not a mirror of the implementation:

* F1  shared HTTP gateway redirect policy: follow_public hop-loop, per-hop SSRF re-pin,
      HTTPS-downgrade block, cross-origin credential drop, 303→GET, final-must-be-HTTPS,
      loop / max-hops, and ``reject`` parity (api behaviour).
* F2  per-format byte limits carried on the content-format registry.
* F5b PDF/DOCX page-cap fail-loud (no silent truncation) + PAGE_LIMIT_EXCEEDED plumbing.
* F3  inline-vs-spill DocumentEnvelope transport + content-addressed round-trip + checksum.
* F4  bounded-label metrics increment on failure (by-construct ``reason``).
* auth /uploads gated by the ``uploads.create`` permission (registered, default-deny).

All tests are pure-unit (no network, no DB): the gateway is driven by a scripted fake
httpx client and ``ssrf_check_url`` is monkeypatched to skip DNS.
"""
from __future__ import annotations

import asyncio
import hashlib
from io import BytesIO

import pytest

from services.api.config import settings
from services.runtime.activities import api_fetch as _api_fetch
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.operations.base import OperationError
from services.runtime.tools.http_gateway import HttpFetchPolicy, HttpFetchResult, fetch as gateway_fetch


# ── fake httpx transport ─────────────────────────────────────────────────────
class _FakeResponse:
    def __init__(self, status: int, headers: dict | None = None, body: bytes = b""):
        self.status_code = status
        self.headers = headers or {}
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_bytes(self):
        yield self._body


class _FakeClient:
    """Returns scripted responses in order; records every request for assertions."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[dict] = []

    def stream(self, method, url, *, headers=None, params=None, json=None,
               data=None, auth=None, extensions=None):
        self.requests.append({"method": method, "url": str(url), "headers": dict(headers or {})})
        return self._responses.pop(0)


@pytest.fixture(autouse=True)
def _skip_dns(monkeypatch):
    """Skip real DNS/SSRF resolution — return a fixed vetted public IP."""
    monkeypatch.setattr(_api_fetch, "ssrf_check_url", lambda url, *, allow_public_http=False: "203.0.113.10")


def _run(coro):
    return asyncio.run(coro)


FOLLOW = HttpFetchPolicy(redirect="follow_public", max_hops=3)


# ── F1: gateway redirect policy ──────────────────────────────────────────────
def test_follow_public_follows_two_hops_to_final_body():
    client = _FakeClient([
        _FakeResponse(301, {"location": "https://b.example/final.pdf"}),
        _FakeResponse(200, body=b"%PDF-final"),
    ])
    result = _run(gateway_fetch(client, "GET", "https://a.example/x.pdf", cap=1024, policy=FOLLOW))
    assert (result.status_code, result.body) == (200, b"%PDF-final")
    assert result.final_url.endswith("final.pdf")  # resolved final url after the hop
    assert [r["url"] for r in client.requests][-1].endswith("final.pdf")


def test_https_downgrade_redirect_is_blocked():
    client = _FakeClient([_FakeResponse(302, {"location": "http://b.example/x.pdf"})])
    with pytest.raises(ApiFetchError) as ei:
        _run(gateway_fetch(client, "GET", "https://a.example/x.pdf", cap=1024, policy=FOLLOW))
    assert ei.value.reason == "redirect"
    assert "downgrade" in str(ei.value).lower()


def test_cross_origin_redirect_drops_credential_headers():
    client = _FakeClient([
        _FakeResponse(301, {"location": "https://evil.example/x.pdf"}),
        _FakeResponse(200, body=b"%PDF-x"),
    ])
    _run(gateway_fetch(
        client, "GET", "https://a.example/x.pdf", cap=1024, policy=FOLLOW,
        headers={"Authorization": "Bearer secret", "Cookie": "s=1", "X-Keep": "1"},
    ))
    hop2 = client.requests[1]["headers"]
    assert "Authorization" not in hop2 and "Cookie" not in hop2  # stripped on origin change
    assert hop2.get("X-Keep") == "1"                             # non-credential header kept


def test_303_redirect_switches_method_to_get():
    client = _FakeClient([
        _FakeResponse(303, {"location": "https://a.example/result"}),
        _FakeResponse(200, body=b"ok"),
    ])
    _run(gateway_fetch(client, "POST", "https://a.example/submit", cap=1024, policy=FOLLOW))
    assert client.requests[1]["method"] == "GET"


def test_final_response_must_be_https_under_follow_public():
    client = _FakeClient([_FakeResponse(200, body=b"<html></html>")])
    with pytest.raises(ApiFetchError, match="HTTPS"):
        _run(gateway_fetch(client, "GET", "http://a.example/x.html", cap=1024, policy=FOLLOW))


def test_redirect_loop_is_blocked():
    client = _FakeClient([_FakeResponse(301, {"location": "https://a.example/x.pdf"})])
    with pytest.raises(ApiFetchError) as ei:
        _run(gateway_fetch(client, "GET", "https://a.example/x.pdf", cap=1024, policy=FOLLOW))
    assert ei.value.reason == "redirect"


def test_max_hops_exceeded_is_blocked():
    client = _FakeClient([
        _FakeResponse(301, {"location": f"https://h{i}.example/x.pdf"}) for i in range(6)
    ])
    with pytest.raises(ApiFetchError, match="hop"):
        _run(gateway_fetch(client, "GET", "https://a.example/x.pdf", cap=1024,
                           policy=HttpFetchPolicy(redirect="follow_public", max_hops=3)))


def test_oversize_body_is_blocked_with_reason():
    client = _FakeClient([_FakeResponse(200, body=b"x" * 100)])
    with pytest.raises(ApiFetchError) as ei:
        _run(gateway_fetch(client, "GET", "https://a.example/x.pdf", cap=10, policy=FOLLOW))
    assert ei.value.reason == "oversize"


def test_reject_policy_blocks_any_redirect_api_parity():
    client = _FakeClient([_FakeResponse(301, {"location": "https://b.example/x"})])
    with pytest.raises(ApiFetchError) as ei:
        _run(gateway_fetch(client, "GET", "https://a.example/x", cap=1024,
                           policy=HttpFetchPolicy(redirect="reject")))
    assert ei.value.reason == "redirect"


# ── F2: per-format registry limits ───────────────────────────────────────────
def test_registry_carries_per_format_byte_and_page_limits():
    from services.runtime.content_formats import classify_content

    pdf = classify_content("a.pdf")
    assert pdf.limits and pdf.limits.max_bytes == settings.doc_limit_pdf_bytes
    assert pdf.limits.max_pages == settings.doc_pdf_max_pages
    assert classify_content("a.html").limits.max_bytes == settings.doc_limit_html_bytes
    assert classify_content("a.md").limits.max_bytes == settings.doc_limit_md_bytes
    assert classify_content("a.csv").limits is None  # table formats carry no doc cap


def test_materialize_rejects_content_over_format_cap():
    from services.runtime.document_content import materialize_document

    oversized = b"a" * (settings.doc_limit_html_bytes + 1)
    with pytest.raises(OperationError, match="giới hạn"):
        materialize_document(oversized, format_id="html", filename="big.html")


# ── F5b: page-cap fail-loud (no silent truncation) ───────────────────────────
def _two_page_pdf() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf_over_page_cap_fails_loud():
    from services.runtime.onboarding.doc_parser import _parse_pdf

    pdf = _two_page_pdf()
    exceeded = _parse_pdf(pdf, len(pdf), max_pages=1)
    assert exceeded["ok"] is False and exceeded["error"] == "PAGE_LIMIT_EXCEEDED"
    ok = _parse_pdf(pdf, len(pdf), max_pages=2)
    assert ok["ok"] is True


def test_docx_over_page_cap_fails_loud():
    from docx import Document
    from services.runtime.onboarding.doc_parser import _parse_docx

    buf = BytesIO()
    Document().save(buf)  # one section
    data = buf.getvalue()
    assert _parse_docx(data, len(data), max_pages=0)["error"] == "PAGE_LIMIT_EXCEEDED"
    assert _parse_docx(data, len(data), max_pages=1)["ok"] is True


def test_materialize_propagates_page_limit_as_operation_error(monkeypatch):
    from services.runtime.onboarding import doc_parser
    from services.runtime import document_content

    monkeypatch.setattr(
        doc_parser, "parse_document_bytes",
        lambda *a, **k: {"ok": False, "error": "PAGE_LIMIT_EXCEEDED", "error_message": "quá dài"},
    )
    with pytest.raises(OperationError, match="cannot parse pdf"):
        document_content.materialize_document(b"%PDF-x", format_id="pdf", filename="x.pdf")


# ── F3: inline-vs-spill transport ────────────────────────────────────────────
class _FakeStore:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, key, body):
        self.objects[key] = body
        return key

    def get(self, key):
        return self.objects[key]


def test_small_document_stays_inline():
    from services.runtime.document_transport import make_envelope

    env = make_envelope("short", {"format": "markdown"}, inline_max_bytes=1024)
    assert env["text"] == "short" and "ref" not in env


def test_large_document_spills_to_content_addressed_ref():
    from services.runtime.document_transport import is_document_ref, make_envelope

    store = _FakeStore()
    text = "y" * 5000
    env = make_envelope(text, {"format": "markdown"}, inline_max_bytes=1024,
                        store=store, run_id="r1", step_id="s1")
    assert "text" not in env and is_document_ref(env["ref"])
    ref = env["ref"]
    assert ref["sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert list(store.objects)[0].startswith("runs/r1/steps/s1/documents/")  # run/step scoped


def test_resolve_document_round_trips_and_verifies_checksum():
    from services.runtime.document_transport import make_envelope, resolve_document

    store = _FakeStore()
    text = "z" * 5000
    env = make_envelope(text, {"format": "markdown"}, inline_max_bytes=1024, store=store)
    assert resolve_document(env, store=store) == text
    # tamper stored bytes → checksum guard fires
    key = next(iter(store.objects))
    store.objects[key] = b"tampered"
    with pytest.raises(OperationError, match="checksum"):
        resolve_document(env, store=store)


# ── F4: bounded-label metrics increment by-construct reason ──────────────────
def test_oversize_increments_bounded_error_metric():
    from prometheus_client import REGISTRY
    from services.runtime.document_content import materialize_document

    labels = {"phase": "parse", "format": "html", "reason": "oversize"}
    before = REGISTRY.get_sample_value("agentops_document_fetch_errors_total", labels) or 0.0
    with pytest.raises(OperationError):
        materialize_document(b"a" * (settings.doc_limit_html_bytes + 1), format_id="html")
    after = REGISTRY.get_sample_value("agentops_document_fetch_errors_total", labels) or 0.0
    assert after == before + 1


# ── auth: /uploads gated by a registered, default-deny permission ────────────
def test_uploads_create_permission_is_registered():
    from services.api.permissions import PERMISSIONS

    assert "uploads.create" in PERMISSIONS  # require_permission("uploads.create") resolves


def test_legacy_empty_document_url_is_healed_to_required_run_input():
    from services.runtime.ai.document_url_inputs import ensure_document_url_run_inputs

    definition = {"steps": [{"id": "reader", "type": "ai_generated", "inputs": {}, "config": {
        "agent_spec": {"agent_id": "reader", "inputs": [], "outputs": [], "operations": [{
            "id": "fetch", "kind": "fetch",
            "params": {"source": "url", "url": "", "content_kind": "document"},
        }]},
    }}], "inputs": []}
    healed = ensure_document_url_run_inputs(definition)
    assert definition["inputs"] == []
    assert healed["inputs"][0]["name"] == "reader_url"
    assert healed["steps"][0]["config"]["agent_spec"]["operations"][0]["params"]["url"] == "${reader_url}"


@pytest.mark.asyncio
async def test_document_resolver_uses_runtime_url_input(monkeypatch):
    import services.runtime.activities.document_fetch as document_fetch
    seen = {}

    async def fake_fetch(params, **_kwargs):
        seen.update(params)
        return {"content_kind": "document", "text": "ok", "metadata": {}}

    monkeypatch.setattr(document_fetch, "fetch_document_url", fake_fetch)
    spec = {"operations": [{"id": "fetch", "kind": "fetch", "params": {
        "source": "url", "url": "${reader_url}", "content_kind": "document",
    }}]}
    await document_fetch.resolve_document_fetch_data(
        spec, None, inputs={"reader_url": "https://example.com/report.pdf"}
    )
    assert seen["url"] == "https://example.com/report.pdf"


# ── F-1: extensionless URL classified by the server Content-Type ─────────────
@pytest.mark.asyncio
async def test_extensionless_url_classifies_by_server_content_type(monkeypatch):
    """RED when the gateway drops response headers (F-1): an article URL with NO file
    extension whose body does not match the PDF/HTML sniff signatures must still be
    classified as a document via the server's ``Content-Type`` header."""
    import services.runtime.activities.document_fetch as df

    captured: dict = {}

    async def _fake_gateway(client, method, url, **_kw):
        # extensionless final url + a body that body-sniff cannot recognise
        # (leading comment, not ``<!doctype html``/``<html``/``%PDF-``).
        return HttpFetchResult(
            status_code=200, body=b"<!-- hdr --><p>xin chao</p>",
            content_type="text/html; charset=utf-8", final_url="https://law.example/article",
        )

    def _fake_materialize(content, *, format_id, filename, store, run_id, step_id):
        captured.update(format_id=format_id, filename=filename)
        return {"content_kind": "document", "text": "xin chao", "metadata": {}}

    monkeypatch.setattr(df, "fetch", _fake_gateway)
    monkeypatch.setattr(df, "materialize_document", _fake_materialize)
    env = await df.fetch_document_url({"url": "https://law.example/article"})
    assert env["content_kind"] == "document"
    # Resolved via Content-Type — extension is absent and body-sniff would have failed.
    assert captured["format_id"] == "html"


# ── P2 (MR!423 review): DOCX zip-bomb + XXE hardening ────────────────────────
def test_docx_decompression_bomb_rejected_before_load(monkeypatch):
    """A .docx whose DECLARED uncompressed total exceeds the cap is refused BEFORE
    python-docx decompresses it into memory — the upstream COMPRESSED byte cap does not
    bound the decompressed footprint, so this guard is what stops a zip-bomb OOM."""
    from docx import Document
    from services.runtime.onboarding import doc_parser

    buf = BytesIO()
    Document().save(buf)  # a real, minimal 1-section docx (parts total tens of KB)
    data = buf.getvalue()

    # A 1-byte ceiling makes the ordinary fixture exceed it — exercises the guard
    # deterministically without shipping a real multi-GB bomb into the repo.
    monkeypatch.setattr(doc_parser, "_docx_max_decompressed_bytes", lambda: 1)
    blocked = doc_parser._parse_docx(data, len(data), max_pages=10)
    assert blocked["ok"] is False
    assert blocked["error"] == "DECOMPRESSION_LIMIT_EXCEEDED"

    # Restored ceiling → the SAME bytes parse fine (guard is a ceiling, not a blanket block).
    monkeypatch.setattr(doc_parser, "_docx_max_decompressed_bytes", lambda: 50 * 1024 * 1024)
    assert doc_parser._parse_docx(data, len(data), max_pages=10)["ok"] is True


def test_docx_xxe_external_entity_is_not_resolved(tmp_path):
    """A crafted .docx whose document.xml declares an external file:// entity must NOT have
    it expanded: python-docx's lxml parser runs with entity resolution disabled, so an XXE
    payload cannot exfiltrate a local file into the extracted text. Either safe outcome is
    accepted (parser refuses the DOCTYPE, OR parses without expanding) — the secret content
    must never appear."""
    import zipfile as _zipfile
    from services.runtime.onboarding.doc_parser import parse_document_bytes

    secret = tmp_path / "secret.txt"
    secret.write_text("XXE_SECRET_MARKER_7f3a2b", encoding="utf-8")

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<!DOCTYPE w:document [ <!ENTITY xxe SYSTEM "file://{secret}"> ]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
    )
    buf = BytesIO()
    with _zipfile.ZipFile(buf, "w", _zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)

    result = parse_document_bytes(buf.getvalue(), "evil.docx", max_pages=10)
    # python-docx must actually OPEN + PARSE the crafted docx (ok=True) — otherwise a future
    # structural rejection would make the "secret absent" assertion pass TRIVIALLY without ever
    # reaching the XML parser's entity-resolution posture. (Verified in review: a permissive
    # resolve_entities=True parser DOES expand the entity and leak the marker, so this genuinely
    # locks the safe path against a future python-docx/lxml regression.)
    assert result.get("ok") is True
    text = (result.get("content") or {}).get("text", "")
    assert "XXE_SECRET_MARKER_7f3a2b" not in text


def test_docx_lying_header_bomb_rejected_with_bounded_memory():
    """A LYING-HEADER zip-bomb — the ZIP central directory declares a tiny uncompressed size
    but the member actually expands to many MB — defeats a *declared-size-only* guard (the small
    declared total passes it), after which python-docx's ``zf.read`` would decompress the real
    bytes and OOM the worker. The streamed ACTUAL-size scan must reject it while keeping transient
    memory bounded, proving the full payload was never materialized into memory."""
    import struct
    import tracemalloc
    import zipfile as _zipfile

    from services.runtime.onboarding import doc_parser

    actual = 64 * 1024 * 1024  # 64 MB actual; headers below are falsified to declare 50 bytes
    raw = BytesIO()
    with _zipfile.ZipFile(raw, "w", _zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"A" * actual)
    blob = bytearray(raw.getvalue())
    # Falsify the uncompressed-size field in BOTH the local file header (PK\x03\x04, +22) and
    # the central-directory header (PK\x01\x02, +24) to a tiny lie.
    for sig, off in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        i = 0
        while True:
            j = blob.find(sig, i)
            if j < 0:
                break
            struct.pack_into("<I", blob, j + off, 50)
            i = j + 4
    data = bytes(blob)

    # Precondition: the DECLARED total is tiny — a declared-size-only guard WRONGLY passes it.
    with _zipfile.ZipFile(BytesIO(data)) as _zf:
        assert sum(info.file_size for info in _zf.infolist()) < doc_parser._docx_max_decompressed_bytes()

    tracemalloc.start()
    tracemalloc.reset_peak()
    result = doc_parser._parse_docx(data, len(data), max_pages=10)
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert result["ok"] is False  # rejected — never handed to python-docx as a parseable doc
    # Transient stayed far below the 64 MB actual size → the bomb was NEVER fully decompressed
    # into memory. A declared-only guard would have passed it and python-docx would have
    # allocated ~64 MB here; this bound is the regression lock for the streamed scan.
    assert peak < 16 * 1024 * 1024
