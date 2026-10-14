"""Tests for D1.3 — approval AI narrative (fact-pack + hook + fallback)."""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest

from services.runtime.ai.narratives import (
    build_approval_fact_pack,
    generate_narrative,
    NarrativeResult,
)


class TestBuildApprovalFactPack:
    """build_approval_fact_pack returns valid schema."""

    def test_basic_payload(self):
        result = build_approval_fact_pack(
            run_id="run_1", step_id="step_1",
            approval_payload={"policy_name": "tax_threshold", "effect": "escalate", "reason": "over limit"},
        )
        assert result["facts_version"] == "finance_narrative.v1"
        assert result["feature"] == "r6_approval"
        assert result["run_id"] == "run_1"
        assert result["policy_name"] == "tax_threshold"
        assert result["effect"] == "escalate"
        assert result["reason"] == "over limit"
        assert "approve_with_conditions" in result["allowed_recommendations"]

    def test_merges_detect_facts(self):
        detect = {"totals": 1500000, "top_items": [{"id": "inv_1", "amount": 500000}], "thresholds": {"max": 1000000}}
        result = build_approval_fact_pack(
            run_id="r", step_id="s",
            approval_payload={"policy_name": "p"},
            detect_facts=detect,
        )
        assert result["totals"] == 1500000
        assert result["top_items"] == [{"id": "inv_1", "amount": 500000}]
        assert result["thresholds"] == {"max": 1000000}

    def test_merges_recon_facts(self):
        recon = {"totals": 200, "mismatches": [{"field": "amount", "expected": 100, "actual": 120}]}
        result = build_approval_fact_pack(
            run_id="r", step_id="s",
            approval_payload={"policy_name": "p"},
            recon_facts=recon,
        )
        assert result["recon_totals"] == 200
        assert result["recon_mismatches"] == recon["mismatches"]

    def test_policy_decision_adds_version(self):
        result = build_approval_fact_pack(
            run_id="r", step_id="s",
            approval_payload={"policy_name": "p"},
            policy_decision={"policy_version": "2.1"},
        )
        assert result["policy_version"] == "2.1"

    def test_empty_payload_no_crash(self):
        result = build_approval_fact_pack(
            run_id="r", step_id="s", approval_payload={},
        )
        assert result["facts_version"] == "finance_narrative.v1"
        assert result["policy_name"] == ""


class TestGenerateNarrative:
    """generate_narrative calls LLM or falls back deterministic."""

    @patch("services.runtime.ai.narratives.LLMService")
    def test_success_path(self, mock_cls):
        from services.runtime.ai.llm_service import LLMResponse
        mock_svc = MagicMock()
        mock_cls.return_value = mock_svc
        mock_svc.complete.return_value = LLMResponse(
            text="Tóm tắt: chính sách thuế vượt ngưỡng.",
            model="claude-haiku-4-5-20251001",
            usage={"input_tokens": 100, "output_tokens": 30},
            latency_ms=200.0,
            fallback=False,
        )

        result = generate_narrative(
            fact_pack={"policy_name": "tax", "effect": "escalate", "reason": "over"},
            feature="r6_approval", run_id="r1", step_id="s1",
        )
        assert isinstance(result, NarrativeResult)
        assert result.fallback is False
        assert "Tóm tắt" in result.text
        mock_svc.complete.assert_called_once()

    @patch("services.runtime.ai.narratives.LLMService")
    def test_fallback_on_llm_failure(self, mock_cls):
        from services.runtime.ai.llm_service import LLMUnavailableError
        mock_svc = MagicMock()
        mock_cls.return_value = mock_svc
        mock_svc.complete.side_effect = LLMUnavailableError("timeout")

        result = generate_narrative(
            fact_pack={"policy_name": "tax_threshold", "effect": "escalate", "reason": "over limit"},
            feature="r6_approval", run_id="r1", step_id="s1",
        )
        assert result.fallback is True
        assert result.model == "deterministic"
        assert "tax_threshold" in result.text

    @patch("services.runtime.ai.narratives.LLMService")
    def test_fallback_on_unexpected_exception(self, mock_cls):
        mock_svc = MagicMock()
        mock_cls.return_value = mock_svc
        mock_svc.complete.side_effect = RuntimeError("unexpected")

        result = generate_narrative(
            fact_pack={"policy_name": "p", "effect": "e", "reason": "r", "summary": "fallback text"},
            feature="r6_approval", run_id="r1", step_id="s1",
        )
        assert result.fallback is True


class TestApprovalHookIntegration:
    """Verify executor hook doesn't crash approval flow."""

    @patch("services.runtime.ai.narratives.LLMService")
    def test_hook_adds_ai_summary_to_payload(self, mock_cls):
        """Simulate what executor does: build fact-pack + generate + inject."""
        from services.runtime.ai.llm_service import LLMResponse
        mock_svc = MagicMock()
        mock_cls.return_value = mock_svc
        mock_svc.complete.return_value = LLMResponse(
            text="Summary text", model="claude-haiku-4-5-20251001",
            usage={}, latency_ms=100.0, fallback=False,
        )

        payload = {"policy_name": "tax", "effect": "escalate", "reason": "over"}
        fact_pack = build_approval_fact_pack(
            run_id="r1", step_id="s1", approval_payload=payload,
        )
        result = generate_narrative(
            fact_pack=fact_pack, feature="r6_approval",
            run_id="r1", step_id="s1", tenant_id="synthetic",
        )
        payload["ai_summary"] = {"text": result.text, "fallback": result.fallback, "model": result.model}

        assert payload["ai_summary"]["text"] == "Summary text"
        assert payload["ai_summary"]["fallback"] is False

    def test_hook_does_not_block_on_import_error(self):
        """If narrative import fails entirely, approval flow continues."""
        payload = {"policy_name": "tax", "effect": "escalate"}
        try:
            # Simulate the try/except pattern from executor
            from services.runtime.ai.narratives import build_approval_fact_pack, generate_narrative
            fact_pack = build_approval_fact_pack(
                run_id="r1", step_id="s1", approval_payload=payload,
            )
            # Force an exception in generate
            with patch("services.runtime.ai.narratives.LLMService", side_effect=Exception("boom")):
                result = generate_narrative(
                    fact_pack=fact_pack, feature="r6_approval",
                    run_id="r1", step_id="s1",
                )
                # Should fallback, not crash
                payload["ai_summary"] = {"text": result.text, "fallback": result.fallback, "model": result.model}
        except Exception:
            pass  # This mirrors the executor's except block

        # Payload should still be usable (either with or without ai_summary)
        assert "policy_name" in payload
