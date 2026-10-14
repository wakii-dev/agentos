"""T-20 (spec kb-policy-chatbot R-27): in-document date extraction + verbatim span.

Pure functions — no DB, no LLM. The contract under test is ADR-0054's amendment:
supersede is decided by the date WRITTEN IN THE DOCUMENT, the date must carry a
verbatim ``verify_span`` evidence string, and anything ambiguous must yield NO date
(so the caller files a conflict instead of guessing).
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge.doc_dates import (
    KIND_EFFECTIVE,
    KIND_ISSUED,
    extract_doc_date,
    verify_doc_date_proposal,
)


@pytest.mark.parametrize("text,iso,kind", [
    # the four forms named in the spec
    ("Quyết định này có hiệu lực thi hành kể từ ngày 01 tháng 10 năm 2026.",
     "2026-10-01", KIND_EFFECTIVE),
    ("Quy định này có hiệu lực từ 01/10/2026 và thay thế bản cũ.",
     "2026-10-01", KIND_EFFECTIVE),
    ("Văn bản có hiệu lực kể từ ngày 15 tháng 9 năm 2026.",
     "2026-09-15", KIND_EFFECTIVE),
    ("Hà Nội, ban hành ngày 15 tháng 9 năm 2026.", "2026-09-15", KIND_ISSUED),
    # tolerant of punctuation + ISO + accent-less / mixed case markers
    ("Ngày ban hành: 15/09/2026", "2026-09-15", KIND_ISSUED),
    ("Hiệu lực: 01/10/2026", "2026-10-01", KIND_EFFECTIVE),
    ("ÁP DỤNG TỪ 2026-10-01 trên toàn hệ thống.", "2026-10-01", KIND_EFFECTIVE),
    ("Hợp đồng ký ngày 03/03/2026.", "2026-03-03", KIND_ISSUED),
])
def test_recognises_vietnamese_date_forms(text, iso, kind):
    got = extract_doc_date(text)
    assert got is not None, text
    assert (got.iso, got.kind) == (iso, kind)


def test_span_is_verbatim_and_reverifies():
    text = ("Điều 12. Hiệu lực\nQuyết định này có hiệu lực thi hành kể từ ngày "
            "01 tháng 10 năm 2026 và thay thế QĐ-2025-004.")
    got = extract_doc_date(text)
    assert got is not None
    # The stored evidence must be a literal slice of the source …
    assert got.span in text
    # … and must independently re-verify through the shared grounding gate.
    assert verify_doc_date_proposal(text, got.iso, got.span) == got.span


def test_effective_outranks_issued():
    text = ("Ban hành ngày 01/09/2026. Quyết định có hiệu lực kể từ ngày "
            "15 tháng 9 năm 2026.")
    got = extract_doc_date(text)
    assert got is not None
    assert (got.iso, got.kind) == ("2026-09-15", KIND_EFFECTIVE)


@pytest.mark.parametrize("text,why", [
    ("Không có ngày nào ở đây.", "no date at all"),
    ("Hà Nội, ngày 15 tháng 9 năm 2026", "bare signature date carries no marker"),
    ("Có hiệu lực từ ngày 31 tháng 02 năm 2026.", "31 February is not a date"),
    ("Có hiệu lực từ ngày 01 tháng 10 năm 2026. Cũng có hiệu lực từ 02/10/2026.",
     "two DIFFERENT effective dates must not be resolved by guessing"),
    ("", "empty document"),
])
def test_ambiguous_or_unmarked_yields_no_date(text, why):
    assert extract_doc_date(text) is None, why


def test_repeated_identical_date_is_not_ambiguous():
    text = ("Có hiệu lực từ ngày 01 tháng 10 năm 2026. Nhắc lại: hiệu lực từ "
            "01/10/2026.")
    got = extract_doc_date(text)
    assert got is not None and got.iso == "2026-10-01"


def test_marker_does_not_reach_across_a_sentence():
    """A marker in an earlier sentence must not classify a later, unrelated date."""
    text = ("Quy định này có hiệu lực từ ngày 01 tháng 10 năm 2026. "
            "Nhân viên nộp đơn trước 3 ngày làm việc. "
            "Biểu mẫu số 02/BM-NS được dùng từ kỳ lương sau.")
    got = extract_doc_date(text)
    assert got is not None and got.iso == "2026-10-01"


@pytest.mark.parametrize("iso,quote", [
    ("2026-10-01", "có hiệu lực từ ngày 02 tháng 10 năm 2026"),   # quote ≠ value
    ("2026-10-01", "ngày này không có trong văn bản"),            # not in source
    ("not-a-date", "có hiệu lực từ ngày 01 tháng 10 năm 2026"),   # bad value
    ("2026-10-01", "   "),                                        # empty quote
])
def test_verify_rejects_unprovable_proposals(iso, quote):
    text = "Quy định có hiệu lực từ ngày 01 tháng 10 năm 2026."
    assert verify_doc_date_proposal(text, iso, quote) is None
