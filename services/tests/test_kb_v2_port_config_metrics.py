"""kb-v2-port T-3 — the 17 ported KB config keys and the metric union.

Config (R-23): every key is ``AGENTOS_*``, read at call time from a config-home
module, with a safe default and a fail-safe parse (junk never raises, never
disables a gate, never stalls ingest). Secrets have no default.

Metrics (R-22): the 33 series v2 declared and v3 lacked are registered ONCE, under
``agentos_kb_*``, next to the 4 v3-only KB series; no series keeps the legacy
prefix (read from ``contracts/naming-map.json``, the rename SoT).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from services.api import config_flags_extra as extra
from services.api import config_tunables as tun
from services.runtime.ai import metrics as ai_metrics  # noqa: F401 - registers series
from services.runtime.knowledge import metrics as kb_metrics
from services.runtime.knowledge import metrics_extra

KB_KEYS = (
    "AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL", "AGENTOS_RERANK_API_KEY",
    "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K", "AGENTOS_RERANK_TIMEOUT_S",
    "AGENTOS_RERANK_MAX_DOC_CHARS", "AGENTOS_KB_OCR_ENABLED", "AGENTOS_KB_OCR_DPI",
    "AGENTOS_KB_OCR_MAX_PAGES", "AGENTOS_KB_OCR_JPEG_QUALITY",
    "AGENTOS_KB_INGEST_MAX_CONCURRENCY", "AGENTOS_KB_CLAIM_PRUNE",
    "AGENTOS_KB_CONDITION_AUDIT", "AGENTOS_KB_FAQ_MAX_PER_SECTION",
    "AGENTOS_KB_FAQ_NEAR_DUP_TAU", "AGENTOS_KB_CHECK_PASSWORD",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in KB_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_seventeen_keys_declared():
    assert len(set(KB_KEYS)) == 17


def test_defaults_are_safe():
    assert tun.get_rerank_backend() == "off"  # no silent endpoint dependency
    assert tun.get_rerank_base_url() == ""    # no localhost default: adapter fails loud
    assert tun.get_rerank_model() == ""
    assert tun.get_rerank_api_key() == ""
    assert tun.get_rerank_top_k() == 20
    assert tun.get_rerank_timeout_s() == 2.0
    assert tun.get_rerank_max_doc_chars() == 1200
    assert tun.kb_ocr_enabled() is True
    assert tun.kb_ocr_enabled_source() == "default"
    assert (tun.kb_ocr_dpi(), tun.kb_ocr_max_pages(), tun.kb_ocr_jpeg_quality()) == (150, 30, 85)
    assert tun.get_kb_ingest_max_concurrency() == 4
    assert tun.get_kb_faq_max_per_section() == 5
    assert tun.get_kb_claim_prune_enabled() is False  # code-OFF until L3 sign-off
    assert extra.kb_condition_audit_enabled() is True
    assert extra.kb_faq_near_dup_threshold() == 0.90
    assert tun.get_kb_check_password() == ""     # secret: never defaulted


def test_env_overrides_are_read_at_call_time(monkeypatch):
    monkeypatch.setenv("AGENTOS_RERANK_BACKEND", " VLLM ")
    monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://reranker:8000/v1 ")
    monkeypatch.setenv("AGENTOS_RERANK_TOP_K", "40")
    monkeypatch.setenv("AGENTOS_KB_OCR_ENABLED", "false")
    monkeypatch.setenv("AGENTOS_KB_CLAIM_PRUNE", "true")
    monkeypatch.setenv("AGENTOS_KB_CONDITION_AUDIT", "0")
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", "0.85")
    monkeypatch.setenv("AGENTOS_KB_CHECK_PASSWORD", " s3cret ")
    assert tun.get_rerank_backend() == "vllm"
    assert tun.get_rerank_base_url() == "http://reranker:8000/v1"
    assert tun.get_rerank_top_k() == 40
    assert tun.kb_ocr_enabled() is False and tun.kb_ocr_enabled_source() == "env"
    assert tun.get_kb_claim_prune_enabled() is True
    assert extra.kb_condition_audit_enabled() is False
    assert extra.kb_faq_near_dup_threshold() == 0.85
    assert tun.get_kb_check_password() == "s3cret"


@pytest.mark.parametrize("raw", ["junk", "0", "-3"])
def test_rerank_numbers_fall_back_on_junk(monkeypatch, raw):
    for key in ("AGENTOS_RERANK_TOP_K", "AGENTOS_RERANK_TIMEOUT_S",
                "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.setenv(key, raw)
    assert (tun.get_rerank_top_k(), tun.get_rerank_timeout_s(),
            tun.get_rerank_max_doc_chars()) == (20, 2.0, 1200)


def test_ocr_render_knobs_are_bounded(monkeypatch):
    monkeypatch.setenv("AGENTOS_KB_OCR_DPI", "9999")
    monkeypatch.setenv("AGENTOS_KB_OCR_JPEG_QUALITY", "500")
    assert (tun.kb_ocr_dpi(), tun.kb_ocr_jpeg_quality()) == (400, 100)
    monkeypatch.setenv("AGENTOS_KB_OCR_DPI", "10")       # below the 36 floor
    monkeypatch.setenv("AGENTOS_KB_OCR_JPEG_QUALITY", "0")
    monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "x")
    assert (tun.kb_ocr_dpi(), tun.kb_ocr_jpeg_quality(), tun.kb_ocr_max_pages()) == (150, 85, 30)


@pytest.mark.parametrize("raw,expected", [("0", 1), ("-2", 1), ("junk", None), ("7", 7)])
def test_worker_bounds_never_reach_zero(monkeypatch, raw, expected):
    monkeypatch.setenv("AGENTOS_KB_INGEST_MAX_CONCURRENCY", raw)
    monkeypatch.setenv("AGENTOS_KB_FAQ_MAX_PER_SECTION", raw)
    assert tun.get_kb_ingest_max_concurrency() == (expected or 4)
    assert tun.get_kb_faq_max_per_section() == (expected or 5)


@pytest.mark.parametrize("raw", ["0", "1.5", "-0.1", "nan-ish"])
def test_unit_thresholds_reject_out_of_range(monkeypatch, raw):
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", raw)
    monkeypatch.setenv("AGENTOS_KB_EVIDENCE_GATE_TAU", raw)
    assert extra.kb_faq_near_dup_threshold() == extra.KB_FAQ_NEAR_DUP_TAU_DEFAULT
    assert extra.kb_evidence_gate_threshold() == extra.KB_EVIDENCE_GATE_TAU_DEFAULT


# v2-only KB series (diff report §16) + the 4 v3-only ones: the union, one name each.
PORTED_KB_SERIES = (
    "address", "address_ambiguous", "approval_stage_pending_blocked",
    "approval_stage_unactionable", "category_classify", "cell_coords",
    "condition_audit", "contact_basis", "display_frame_strip",
    "faq_published_unservable", "faq_revise", "infra_error", "ocr_document_seconds",
    "ocr_failures", "ocr_pages", "ocr_sanitized", "ocr_stage_seconds", "ocr_tokens",
    "pdf_docs_image_pages_unread", "pdf_image_pages_unread", "rerank_degraded",
    "rerank_query_fold", "rerank_seconds", "rerank", "rewrite_standalone",
    "salvage_outcome", "shorthand_source", "table_quarantined",
    "table_verify_findings", "tool_calls", "tool_planner", "turn_outcome_lost",
    "turn_outcome",
)
V3_ONLY_KB_SERIES = ("conflict_blocked", "derive_empty_sections", "doc_date_missing")


def _registered() -> set[str]:
    # prometheus_client strips ``_total`` from a Counter's family name.
    return {m.name for m in REGISTRY.collect()}


def test_ported_series_registered_under_agentos_names():
    assert len(PORTED_KB_SERIES) == 33
    names = _registered()
    missing = [s for s in PORTED_KB_SERIES + V3_ONLY_KB_SERIES
               if f"agentos_kb_{s}" not in names]
    assert missing == []
    naming = json.loads((Path(__file__).resolve().parents[2]
                         / "contracts" / "naming-map.json").read_text())
    (legacy_prefix,) = naming["metric_prefix"]  # the one pre-rename prefix
    assert not [n for n in names if n.startswith(f"{legacy_prefix}kb_")]


def test_bounded_label_helpers_fold_unknown_values():
    before = kb_metrics.RERANK_DEGRADED.labels(reason="other")._value.get()
    kb_metrics.record_rerank_degraded("martian")
    assert kb_metrics.RERANK_DEGRADED.labels(reason="other")._value.get() == before + 1
    before = metrics_extra.INFRA_ERROR_TOTAL.labels(stage="other")._value.get()
    metrics_extra.record_infra_error("martian")
    assert metrics_extra.INFRA_ERROR_TOTAL.labels(stage="other")._value.get() == before + 1


def test_measure_rerank_observes_even_on_failure():
    hist = kb_metrics.RERANK_LATENCY.labels(backend="mock")
    before = hist._sum.get()
    with pytest.raises(RuntimeError), kb_metrics.measure_rerank("mock"):
        raise RuntimeError("endpoint down")
    assert hist._sum.get() > before
