"""R-7 (spec ``kb-faq-admin-restore``, RCA F-5 / F-8): fail loud at the ingest and
derive boundaries.

Red-when-removed map:

* ``TestStubPage``          — **the F-8 anchor**: a URL page whose stored text is only
                              the client-rendering placeholder (v3 doc 307, 45
                              characters) is ``incomplete`` with
                              ``incomplete_empty_text``, not ``ready``. Drop the stub
                              rule and ``test_a_javascript_stub_is_held`` goes red.
                              The other direction: a page that carries its content AND
                              a ``<noscript>`` banner, a paragraph that discusses
                              JavaScript, and a short real policy all stay ``ready``.
* ``TestStubOnPostgres``    — PG-only, through the REAL writer (``mark_ready``): the
                              status, the paired ``error_code`` CHECK, the flags.
* ``TestDeriveMaxTokensMetric`` — F-5: ``agentos_kb_derive_max_tokens_hit_total``
                              counts a derivation call whose output reached its cap,
                              counts nothing below it, never raises, and is on the
                              default registry the worker ``/metrics`` serves as soon as
                              the activities package (``kb_derive``) is imported.
"""
from __future__ import annotations

import json

import pytest
from prometheus_client import REGISTRY, generate_latest

from services.runtime.knowledge import doc_quality as dq
from services.runtime.knowledge import metrics_extra
from services.runtime.knowledge.doc_ingest import mark_ready
from services.tests.test_kb_doc_quality import (
    DECISION_PAGE_WITH_APPENDIX,
    _row,
    _seed_document,
)

#: The doc-307 shape, written synthetically: everything the URL ingest stored.
JS_STUB = "You need to enable JavaScript to run this app."


class TestStubPage:
    def test_a_javascript_stub_is_held(self) -> None:
        quality = dq.assess(JS_STUB)

        assert (quality.status, quality.error_code) == (
            dq.INCOMPLETE_STATUS, dq.EMPTY_TEXT_ERROR_CODE)
        assert quality.body_chars == 0
        assert quality.flags["empty_text"] is True and quality.flags["stub_lines"] == 1

    @pytest.mark.parametrize("stub", [
        "<noscript>Please enable JavaScript to continue.</noscript>",
        "JavaScript is required to view this page",
        "Vui lòng bật JavaScript để sử dụng ứng dụng.",
        "Portal Nhân sự\nWe're sorry but this site doesn't support JavaScript disabled.",
    ])
    def test_the_stub_vocabulary_is_data_not_one_string(self, stub: str) -> None:
        """Other wordings of the same placeholder (and a page title next to it) are
        caught by the same rule — the list is data, not an ``if`` for doc 307."""
        assert dq.assess(stub).error_code == dq.EMPTY_TEXT_ERROR_CODE

    def test_a_page_with_content_and_a_noscript_banner_stays_ready(self) -> None:
        """Server-rendered pages often carry the banner AND the full text."""
        quality = dq.assess(JS_STUB + "\n" + DECISION_PAGE_WITH_APPENDIX)

        assert (quality.status, quality.error_code) == ("ready", None)
        assert quality.flags["stub_lines"] == 1 and quality.flags["empty_text"] is False

    def test_a_paragraph_about_javascript_is_content(self) -> None:
        paragraph = ("Hướng dẫn: nếu trình duyệt báo cần enable JavaScript, " * 6).strip()
        assert len(paragraph) > dq.STUB_LINE_MAX_CHARS
        assert dq.stub_lines(paragraph) == ()

    def test_shortness_alone_still_holds_nothing(self) -> None:
        """The module's standing rule (R-8 'không bị đánh dấu oan'): a three-line
        complete policy, or empty text, is not held for being short."""
        assert dq.assess("Phụ cấp ca đêm là 200.000 đồng mỗi ca.").status == "ready"
        assert dq.assess("").status == "ready"

    def test_a_status_already_held_passes_through(self) -> None:
        quality = dq.assess(JS_STUB, base_status="ocr_review")
        assert (quality.status, quality.error_code) == ("ocr_review", None)
        assert quality.flags["empty_text"] is True    # evidence still recorded

    def test_the_reason_code_is_distinct(self) -> None:
        codes = {dq.HOLLOW_ERROR_CODE, dq.BROKEN_TEXT_ERROR_CODE, dq.EMPTY_TEXT_ERROR_CODE}
        assert len(codes) == 3 and all(c.startswith("incomplete_") for c in codes)


class TestStubOnPostgres:
    def test_the_writer_holds_a_stub_page(self, pg_conn) -> None:
        document_id = _seed_document(pg_conn, JS_STUB, title="portal.html")

        status = mark_ready(pg_conn, document_id)
        pg_conn.commit()

        assert status == dq.INCOMPLETE_STATUS
        row = _row(pg_conn, document_id)
        assert (row["status"], row["error_code"]) == (
            dq.INCOMPLETE_STATUS, dq.EMPTY_TEXT_ERROR_CODE)
        flags = row["quality_flags"]
        flags = json.loads(flags) if isinstance(flags, str) else flags
        assert flags["empty_text"] is True and flags["stub_lines"] == 1


def _hits(feature: str = "kb_derive") -> float:
    value = REGISTRY.get_sample_value(
        "agentos_kb_derive_max_tokens_hit_total", {"feature": feature})
    return float(value or 0.0)


class TestDeriveMaxTokensMetric:
    def test_a_call_at_the_cap_is_counted(self) -> None:
        before = _hits()
        assert metrics_extra.record_derive_max_tokens_hit(
            {"output_tokens": 4096}, max_tokens=4096) is True
        assert _hits() == before + 1

    @pytest.mark.parametrize("usage,cap", [
        ({"output_tokens": 812}, 4096),
        ({}, 4096),
        (None, 4096),
        ({"output_tokens": "garbled"}, 4096),
        ({"output_tokens": 4096}, 0),
    ])
    def test_below_the_cap_or_garbled_counts_nothing(self, usage, cap) -> None:
        before = _hits()
        assert metrics_extra.record_derive_max_tokens_hit(usage, max_tokens=cap) is False
        assert _hits() == before

    def test_the_series_is_on_the_worker_registry_from_import(self) -> None:
        """The worker serves the default registry; the activities package imports
        ``kb_derive`` at start, which imports the series — so it scrapes as a number
        (0 = the R-7 target) before any derivation ran."""
        import services.runtime.activities.kb_derive  # noqa: F401

        exposition = generate_latest(REGISTRY).decode()
        assert 'agentos_kb_derive_max_tokens_hit_total{feature="kb_derive"}' in exposition
