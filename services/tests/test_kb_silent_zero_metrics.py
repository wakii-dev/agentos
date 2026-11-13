"""TD-0287 / TD-0294 — two KB "nothing happened" outcomes are now counted.

* a section the FAQ proposer answers with zero proposals (no error) used to leave no trace;
* a ready document whose own date cannot be proved never auto-supersedes, and nobody could
  see how often that happens (so the marker list could only be extended by guesswork).
Deterministic: mock proposer, no DB, no model.
"""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.knowledge import faq_gen
from services.runtime.knowledge import metrics as kbm
from services.runtime.knowledge.doc_dates import MISSING_REASONS, extract_doc_date


def _value(counter, **labels) -> float:
    return counter.labels(**labels)._value.get()


def test_a_section_with_zero_proposals_is_counted():
    before = _value(kbm.DERIVE_EMPTY_SECTIONS, proposer=faq_gen.PROPOSER_MOCK)
    empty = SimpleNamespace(ord=3, section_path="Điều 1", text="")  # mock yields nothing
    out = faq_gen.propose_for_sections([empty], tenant_id="t", mock=True)
    assert out.faqs == () and out.facts == () and out.errors == ()
    assert _value(kbm.DERIVE_EMPTY_SECTIONS, proposer=faq_gen.PROPOSER_MOCK) == before + 1


def test_every_undated_document_is_counted_by_reason():
    cases = {
        "empty": "   ",
        "no_marked_date": "Quy định về nghỉ phép. Nhân viên được nghỉ 12 ngày.",
    }
    for reason, text in cases.items():
        assert reason in MISSING_REASONS
        before = _value(kbm.DOC_DATE_MISSING, reason=reason)
        assert extract_doc_date(text) is None
        assert _value(kbm.DOC_DATE_MISSING, reason=reason) == before + 1, reason
