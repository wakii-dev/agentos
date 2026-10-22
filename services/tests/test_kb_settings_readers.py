"""KB settings → runtime readers (spec kb-v2-port T-16b / R-23).

T-16 built the store; this suite pins that EVERY runtime reader resolves through
``kb_settings_store.effective`` (DB override → env seed → default), so an admin save
changes the next ingest / turn with no redeploy. Each test stores an override in
``tenant_config`` (platform scope) with NO env set and asserts the reader used it —
reverting a reader to its ``config_*`` env accessor turns its test red.
"""
from __future__ import annotations

import asyncio

import pytest

from services.api.app import get_store
from services.runtime import kb_settings_store as kbs
from services.runtime.governance_policy_store import PLATFORM_TENANT
from services.runtime.tenant_config_store import set_value
from services.tests.test_kb_pdf_ocr import PDF_MIME, TENANT, _scanned_pdf


def _bust() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for d in kbs.KB_SETTINGS:
        monkeypatch.delenv(d.env_key, raising=False)
    # Another suite may have built worker activities with ITS store (which binds it);
    # resolve through this process's API store like the admin route writes to.
    monkeypatch.setattr(kbs, "_bound_store", None)
    _bust()
    yield
    _bust()


def _save(key: str, value: object) -> None:
    """Store an override exactly as the admin PUT does (typed → canonical text)."""
    from services.runtime.admin_settings import coerce_setting, serialize_setting

    defn = kbs.get_setting_def(key)
    set_value(get_store(), PLATFORM_TENANT, key,
              serialize_setting(defn, coerce_setting(defn, value)))
    _bust()


# ── ingest ──────────────────────────────────────────────────────────────────

def test_ingest_semaphore_uses_the_stored_limit():
    from services.runtime import activity_slots

    seed = kbs.effective("kb.ingest.max_concurrency")
    want = 7 if seed != 7 else 9
    _save("kb.ingest.max_concurrency", want)

    async def _limit() -> int:
        return activity_slots._memory_slot()[1]

    assert asyncio.run(_limit()) == want


def test_faq_generation_caps_at_the_stored_max_per_section():
    from services.runtime.knowledge import faq_gen

    _save("kb.faq.max_per_section", 1)
    raw = [{"question": f"Câu hỏi số {i}?", "answer_spans": [f"Đáp án {i}."]}
           for i in range(3)]
    assert len(faq_gen._coerce_faqs(raw, 0)) == 1


def test_near_duplicate_flag_uses_the_stored_tau():
    """0.95-similar pair: the default τ (0.90) flags it, a stored τ of 0.99 does not."""
    from services.tests.test_kb_faq_near_dup import (
        A_PHARMACY, A_SHOP, Q_PHARMACY, Q_SHOP, _insert, _row,
    )

    _save("kb.faq.near_dup_tau", 0.99)
    _insert(Q_SHOP, A_SHOP, cos=1.0)
    row = _row(_insert(Q_PHARMACY, A_PHARMACY, cos=0.95))
    assert row["needs_dup_review"] is False, "0.95 < stored τ=0.99 ⇒ no flag"


# ── OCR ─────────────────────────────────────────────────────────────────────

class _Stop(Exception):
    pass


def test_ocr_kill_switch_reads_the_store(monkeypatch):
    """Default is ON; a stored ``false`` must refuse the scan before any render."""
    from services.runtime.knowledge import pdf_ocr
    from services.runtime.knowledge.source_parse import SourceParseError, to_markdown

    rendered: list[int] = []

    def _render(doc, index, *, dpi, quality):
        rendered.append(index)
        raise _Stop

    monkeypatch.setattr(pdf_ocr, "_render_page_jpeg", _render)
    _save("kb.ocr.enabled", False)
    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(2), "scan.pdf", PDF_MIME, tenant_id=TENANT)
    assert err.value.code == "scanned_pdf"
    assert rendered == [], "OCR must not start when the stored kill-switch is off"


def test_ocr_render_uses_the_stored_dpi_and_quality(monkeypatch):
    from services.runtime.knowledge import pdf_ocr

    seen: dict[str, int] = {}

    def _render(doc, index, *, dpi, quality):
        seen.update(dpi=dpi, quality=quality)
        raise _Stop

    monkeypatch.setattr(pdf_ocr, "_render_page_jpeg", _render)
    _save("kb.ocr.dpi", 72)
    _save("kb.ocr.jpeg_quality", 41)
    with pytest.raises(_Stop):
        pdf_ocr.ocr_pdf_to_markdown(_scanned_pdf(1), filename="scan.pdf",
                                    tenant_id=TENANT, service=object())
    assert seen == {"dpi": 72, "quality": 41}


def test_ocr_page_cap_uses_the_stored_max_pages():
    from services.runtime.knowledge import pdf_ocr

    _save("kb.ocr.max_pages", 2)
    with pytest.raises(pdf_ocr.OcrPageCapExceeded):
        pdf_ocr.ocr_pdf_to_markdown(_scanned_pdf(3), filename="scan.pdf",
                                    tenant_id=TENANT, page_count=3, service=object())


# ── rerank ──────────────────────────────────────────────────────────────────

@pytest.fixture
def _fresh_rerank_cache():
    from services.runtime.knowledge import rerank
    rerank.reset_provider_cache()
    yield
    rerank.reset_provider_cache()


def test_rerank_provider_uses_stored_backend_model_and_timeout(monkeypatch,
                                                                _fresh_rerank_cache):
    from services.runtime.knowledge import rerank
    from services.runtime.knowledge.rerank_adapters import VllmRerankProvider

    monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://vllm.test:8000/v1")
    assert rerank.get_rerank_provider() is None, "seed default is off"

    _save("kb.rerank.backend", "vllm")
    _save("kb.rerank.model", "BAAI/bge-reranker-v2-m3")
    _save("kb.rerank.timeout_s", 1.5)
    provider = rerank.get_rerank_provider()
    assert isinstance(provider, VllmRerankProvider)
    assert provider.model_id == "BAAI/bge-reranker-v2-m3"
    assert provider._timeout_s == 1.5

    _save("kb.rerank.timeout_s", 3.0)
    assert rerank.get_rerank_provider()._timeout_s == 3.0, (
        "a timeout edit must rebuild the cached provider")


def test_rerank_budget_and_passage_cap_use_the_store(monkeypatch):
    from services.runtime.knowledge import rerank

    calls: list[list[str]] = []

    class _Recorder:
        backend = "mock"

        def score(self, query, passages):
            calls.append(list(passages))
            return [float(i) for i in range(len(passages))]

    monkeypatch.setattr(rerank, "get_rerank_provider", lambda: _Recorder())
    _save("kb.rerank.top_k", 2)
    _save("kb.rerank.max_doc_chars", 100)
    hits = [{"chunk_id": i, "text": "x" * 500} for i in range(4)]
    rerank.rerank_hits(hits, query_text="phụ cấp")
    assert len(calls) == 1 and len(calls[0]) == 2
    assert all(len(p) <= 100 for p in calls[0])


# ── answer path ─────────────────────────────────────────────────────────────

def test_condition_audit_switch_reads_the_store():
    from services.runtime.ai import kb_condition_audit

    assert kb_condition_audit.enabled() is True, "seed default is ON"
    _save("kb.answer.condition_audit", False)
    assert kb_condition_audit.enabled() is False


# ── worker bind ─────────────────────────────────────────────────────────────

def test_worker_entrypoint_binds_the_store(monkeypatch):
    """The worker has no ``services.api.app`` to resolve through: building its
    activities must bind the boot store, or every reader there falls back to env."""
    from services.runtime import worker_activities

    monkeypatch.setattr(kbs, "_bound_store", None)
    store = get_store()
    worker_activities.all_activities(name_filter=lambda _name: False, store=store)
    assert kbs._bound_store is store
