"""Unit tests for D1.1 (R4 anomaly) + D1.2 (R5 summary) narrative generation."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from services.runtime.ai.narratives import (
    NarrativeResult,
    build_anomaly_fact_pack,
    build_report_fact_pack,
    generate_narrative,
    _deterministic_summary,
)
from services.runtime.ai.llm_service import LLMUnavailableError


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def gap_result():
    return {"total_flagged": 12, "summary": "12 hoá đơn lệch số liệu"}


@pytest.fixture
def logic_result():
    return {"total_flagged": 3, "summary": "3 lỗi logic thuế suất"}


@pytest.fixture
def unissued_result():
    return {"total_flagged": 5, "summary": "5 hoá đơn chưa phát hành"}


@pytest.fixture
def recon_result():
    return {"row_count": 150, "output_path": "/tmp/DS_HD_Lech.xlsx"}


@pytest.fixture
def mock_store():
    """Minimal store mock. The narrative idempotency check reads existing audit
    events via ``store.list_audit_for_run(run_id, limit=...)`` (NOT ``list_audit``),
    so stub THAT method — default empty = no cached narrative → the LLM path runs."""
    store = MagicMock()
    store.list_audit.return_value = []
    store.list_audit_for_run.return_value = []
    return store


# ── Test 1: build_anomaly_fact_pack schema ──────────────────────────────────

def test_build_anomaly_fact_pack_valid_schema(gap_result, logic_result, unissued_result):
    fp = build_anomaly_fact_pack(
        run_id="run-001",
        gap_result=gap_result,
        logic_result=logic_result,
        unissued_result=unissued_result,
    )
    assert fp["facts_version"] == "finance_narrative.v1"
    assert fp["run_id"] == "run-001"
    assert fp["totals"]["gap_flagged"] == 12
    assert fp["totals"]["logic_flagged"] == 3
    assert fp["totals"]["unissued_flagged"] == 5
    assert fp["totals"]["anomaly_count"] == 20
    assert isinstance(fp["top_items"], list)
    assert len(fp["top_items"]) == 3  # one per detector with flagged > 0
    assert "thresholds" in fp
    assert "allowed_recommendations" in fp
    assert "review_gap_items" in fp["allowed_recommendations"]


# ── Test 2: build_report_fact_pack schema ───────────────────────────────────

def test_build_report_fact_pack_valid_schema(recon_result):
    fp = build_report_fact_pack(run_id="run-002", recon_result=recon_result)
    assert fp["facts_version"] == "finance_narrative.v1"
    assert fp["run_id"] == "run-002"
    assert fp["totals"]["row_count"] == 150
    assert fp["totals"]["anomaly_count"] == 0
    assert isinstance(fp["top_items"], list)
    assert "allowed_recommendations" in fp


def test_build_report_fact_pack_with_detect_facts(recon_result, gap_result, logic_result, unissued_result):
    detect_fp = build_anomaly_fact_pack(
        run_id="run-002",
        gap_result=gap_result,
        logic_result=logic_result,
        unissued_result=unissued_result,
    )
    fp = build_report_fact_pack(run_id="run-002", recon_result=recon_result, detect_facts=detect_fp)
    assert fp["totals"]["anomaly_count"] == 20
    assert len(fp["top_items"]) == 3


# ── Test 3: generate_narrative success (LLM returns grounded text) ──────────

def test_generate_narrative_success(mock_store, gap_result, logic_result, unissued_result):
    fp = build_anomaly_fact_pack(
        run_id="run-003", gap_result=gap_result,
        logic_result=logic_result, unissued_result=unissued_result,
    )
    # LLM returns text that only uses numbers from fact-pack
    grounded_text = "Phát hiện 20 bất thường: 12 lệch số liệu, 3 lỗi logic, 5 chưa phát hành."

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        instance = MockSvc.return_value
        instance.complete.return_value = SimpleNamespace(
            text=grounded_text, model="claude-haiku-4-5-20251001",
            usage={"input_tokens": 10, "output_tokens": 20},
            latency_ms=100, fallback=False, raw_response=None,
        )
        result = generate_narrative(
            fact_pack=fp, feature="r4_anomaly",
            run_id="run-003", step_id="detect_anomalies", store=mock_store,
        )

    assert result.text == grounded_text
    assert result.claims_validated is True
    assert result.fallback is False
    assert result.model == "claude-haiku-4-5-20251001"


# ── Test 4: generate_narrative with ungrounded claims → fallback ────────────

def test_generate_narrative_ungrounded_fallback(mock_store, gap_result, logic_result, unissued_result):
    fp = build_anomaly_fact_pack(
        run_id="run-004", gap_result=gap_result,
        logic_result=logic_result, unissued_result=unissued_result,
    )
    # LLM fabricates number 999 not in fact-pack
    fabricated_text = "Phát hiện 999 bất thường nghiêm trọng cần xử lý ngay."

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        instance = MockSvc.return_value
        instance.complete.return_value = SimpleNamespace(
            text=fabricated_text, model="claude-haiku-4-5-20251001",
            usage={}, latency_ms=50, fallback=False, raw_response=None,
        )
        result = generate_narrative(
            fact_pack=fp, feature="r4_anomaly",
            run_id="run-004", step_id="detect_anomalies", store=mock_store,
        )

    assert result.fallback is True
    assert result.claims_validated is False
    assert len(result.ungrounded_claims) > 0
    # Fallback text uses deterministic template
    assert "run-004" in result.text
    assert "20" in result.text  # anomaly_count from fact-pack


# ── Test 5: generate_narrative LLM unavailable → fallback ───────────────────

def test_generate_narrative_llm_unavailable(mock_store, gap_result, logic_result, unissued_result):
    fp = build_anomaly_fact_pack(
        run_id="run-005", gap_result=gap_result,
        logic_result=logic_result, unissued_result=unissued_result,
    )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        instance = MockSvc.return_value
        instance.complete.side_effect = LLMUnavailableError("timeout")
        result = generate_narrative(
            fact_pack=fp, feature="r4_anomaly",
            run_id="run-005", step_id="detect_anomalies", store=mock_store,
        )

    assert result.fallback is True
    assert result.model == "deterministic"
    assert "run-005" in result.text


# ── Test 6: idempotency — second call returns cached ────────────────────────

def test_generate_narrative_idempotent(mock_store, gap_result, logic_result, unissued_result):
    fp = build_anomaly_fact_pack(
        run_id="run-006", gap_result=gap_result,
        logic_result=logic_result, unissued_result=unissued_result,
    )

    # Simulate existing audit event (idempotency reads via list_audit_for_run)
    mock_store.list_audit_for_run.return_value = [
        {
            "event_type": "ai.narrative.r4_anomaly",
            "payload_json": {"text": "cached narrative", "model": "cached", "fallback": False},
        }
    ]

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        result = generate_narrative(
            fact_pack=fp, feature="r4_anomaly",
            run_id="run-006", step_id="detect_anomalies", store=mock_store,
        )
        # LLMService should NOT be instantiated
        MockSvc.return_value.complete.assert_not_called()

    assert result.text == "cached narrative"
    assert result.model == "cached"


# ── Test 7: deterministic summary templates ─────────────────────────────────

def test_deterministic_summary_r4():
    fp = {
        "run_id": "run-007",
        "totals": {"anomaly_count": 15, "gap_flagged": 8, "logic_flagged": 4, "unissued_flagged": 3},
        "top_items": [{"detector": "gap", "count": 8, "summary": ""}],
    }
    text = _deterministic_summary(fp, "r4_anomaly")
    assert "run-007" in text
    assert "15" in text
    assert "8" in text


def test_deterministic_summary_r5():
    fp = {
        "run_id": "run-008",
        "totals": {"row_count": 200, "anomaly_count": 10, "delta_amount": 0},
        "top_items": [],
    }
    text = _deterministic_summary(fp, "r5_summary")
    assert "run-008" in text
    assert "200" in text
    assert "10" in text


# ── G1 + G5: redaction round-trip in the LLM narrative path ─────────────────
# Identity in the fact-pack must be MASKED before the prompt reaches the LLM,
# and the LLM response must have identity RESTORED via the token map (no raw
# «TYPE_N» sentinel ever leaks to the user). Amounts stay real (finance policy).

# SYNTHETIC identity values — obviously fake (Mẫu = "Sample", repeating digits).
_FAKE_NAME = "Công Ty Mẫu Sigma"
_FAKE_MST = "9999900042"


def _identity_fact_pack(run_id: str) -> dict:
    """A fact-pack carrying synthetic identity in a free-text field + real amount."""
    return {
        "facts_version": "finance_narrative.v1",
        "run_id": run_id,
        "totals": {"row_count": 150, "anomaly_count": 20, "delta_amount": 0},
        "top_items": [
            {"detector": "gap", "count": 20,
             "summary": f"{_FAKE_NAME} (MST {_FAKE_MST}) lệch số liệu"},
        ],
        "thresholds": {"warn": 5, "error": 20},
        "allowed_recommendations": ["review_reconciliation_gaps"],
    }


def test_narrative_prompt_masks_identity(mock_store):
    """The user_prompt sent to the LLM must NOT contain raw identity."""
    fp = _identity_fact_pack("run-g1-001")
    captured: dict = {}

    def _capture(**kwargs):
        captured.update(kwargs)
        # Echo back the masked tokens (as a real model might) to exercise G5.
        return SimpleNamespace(
            text="Tóm tắt: 20 bất thường tại «NAME_1» (MST «TAXID_1»).",
            model="claude-haiku-4-5-20251001", usage={}, latency_ms=10,
            fallback=False, raw_response=None,
        )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        MockSvc.return_value.complete.side_effect = _capture
        generate_narrative(
            fact_pack=fp, feature="r5_summary",
            run_id="run-g1-001", step_id="report", store=mock_store,
        )

    prompt = captured["user_prompt"]
    # Raw identity must be absent from the prompt (G1).
    assert _FAKE_NAME not in prompt
    assert _FAKE_MST not in prompt
    # Tokens must be present instead.
    assert "«NAME_1»" in prompt or "«TAXID_1»" in prompt
    # Real amount preserved (de-identified amounts policy).
    assert "150" in prompt


def test_narrative_response_restores_identity(mock_store):
    """The returned narrative must have tokens restored to real identity (G5)."""
    fp = _identity_fact_pack("run-g5-001")

    def _echo(**kwargs):
        return SimpleNamespace(
            text="Tóm tắt: 20 bất thường tại «NAME_1» (MST «TAXID_1»).",
            model="claude-haiku-4-5-20251001", usage={}, latency_ms=10,
            fallback=False, raw_response=None,
        )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        MockSvc.return_value.complete.side_effect = _echo
        result = generate_narrative(
            fact_pack=fp, feature="r5_summary",
            run_id="run-g5-001", step_id="report", store=mock_store,
        )

    # Identity restored for the user.
    assert _FAKE_NAME in result.text
    assert _FAKE_MST in result.text
    # No raw sentinel leaks.
    assert "«" not in result.text
    assert "»" not in result.text
    assert result.fallback is False


def test_narrative_strips_unresolved_tokens(mock_store):
    """An unmapped sentinel echoed by the model is scrubbed, never shown raw."""
    fp = _identity_fact_pack("run-g5-002")

    def _bogus_token(**kwargs):
        # «NAME_99» was never created in the token map → must be stripped.
        return SimpleNamespace(
            text="Tóm tắt 20 mục bởi «NAME_99».",
            model="claude-haiku-4-5-20251001", usage={}, latency_ms=10,
            fallback=False, raw_response=None,
        )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        MockSvc.return_value.complete.side_effect = _bogus_token
        result = generate_narrative(
            fact_pack=fp, feature="r5_summary",
            run_id="run-g5-002", step_id="report", store=mock_store,
        )

    assert "«NAME_99»" not in result.text
    assert "«" not in result.text


def test_narrative_fails_closed_without_policy(mock_store):
    """No registered policy → deterministic fallback, LLM never called (no leak)."""
    fp = _identity_fact_pack("run-g1-002")

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        result = generate_narrative(
            fact_pack=fp, feature="r5_summary",
            run_id="run-g1-002", step_id="report", store=mock_store,
            domain="unregistered_domain",
        )
        MockSvc.return_value.complete.assert_not_called()

    assert result.fallback is True
    assert result.model == "deterministic"


def test_narrative_r6_approval_round_trip(mock_store):
    """G1+G5 for the approval path (no grounding): identity masked in the prompt,
    restored in the user-facing summary, no «TYPE_N» sentinel leaks."""
    from services.runtime.ai.narratives import build_approval_fact_pack

    fp = build_approval_fact_pack(
        run_id="run-g1-r6", step_id="gate",
        approval_payload={
            "policy_name": "escalation_policy",
            "effect": "escalate",
            # SYNTHETIC identity embedded in a free-text field.
            "reason": f"{_FAKE_NAME} (MST {_FAKE_MST}) vượt ngưỡng",
            "summary": "",
        },
    )
    captured: dict = {}

    def _capture(**kwargs):
        captured.update(kwargs)
        # Model echoes the masked tokens back.
        return SimpleNamespace(
            text="Duyệt cho «NAME_1» (MST «TAXID_1»).",
            model="claude-haiku-4-5-20251001", usage={}, latency_ms=10,
            fallback=False, raw_response=None,
        )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        MockSvc.return_value.complete.side_effect = _capture
        result = generate_narrative(
            fact_pack=fp, feature="r6_approval",
            run_id="run-g1-r6", step_id="gate", store=mock_store,
        )

    # G1: raw identity absent from the prompt actually sent to the LLM.
    prompt = captured["user_prompt"]
    assert _FAKE_NAME not in prompt
    assert _FAKE_MST not in prompt
    assert "«NAME_1»" in prompt or "«TAXID_1»" in prompt
    # G5: identity restored in the user-facing summary, no sentinel leak.
    assert _FAKE_NAME in result.text
    assert _FAKE_MST in result.text
    assert "«" not in result.text and "»" not in result.text
    assert result.fallback is False


def test_narrative_token_index_digit_not_grounded(mock_store):
    """Adversarial G5/grounding interaction: a token's index digit (e.g. the 7 in
    «NAME_7») must NOT be treated as a fabricated numeric claim. Grounding runs on
    the token-stripped raw output, so only the real fact-pack number (20) is
    grounded and the narrative does NOT fall back."""
    fp = _identity_fact_pack("run-g5-003")

    def _echo(**kwargs):
        # Index 7 is NOT a number anywhere in the fact-pack; 20 IS.
        return SimpleNamespace(
            text="Tóm tắt: 20 bất thường tại «NAME_7» (MST «TAXID_7»).",
            model="claude-haiku-4-5-20251001", usage={}, latency_ms=10,
            fallback=False, raw_response=None,
        )

    with patch("services.runtime.ai.narratives.LLMService") as MockSvc:
        MockSvc.return_value.complete.side_effect = _echo
        result = generate_narrative(
            fact_pack=fp, feature="r5_summary",
            run_id="run-g5-003", step_id="report", store=mock_store,
        )

    # Index digits scrubbed (unmapped tokens) → no spurious ungrounded claim.
    assert result.fallback is False
    assert result.claims_validated is True
    # No sentinel survives to the user.
    assert "«" not in result.text and "»" not in result.text
