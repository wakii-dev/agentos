"""AI narrative generation for workflow steps (detect, reconcile, approval).

Provides fact-pack builders and a unified generate_narrative entry point.
Each feature builds a structured fact-pack, then calls LLMService for
natural-language summary with deterministic fallback on failure.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from .llm_service import LLMResponse, LLMService, LLMUnavailableError

logger = logging.getLogger(__name__)

_TOP_N = 5

# Mirror redactor token format «TYPE_N» — used to scrub any sentinel that the
# token map could not resolve so users never see raw redaction tokens (G5).
_LEFTOVER_TOKEN_RE = re.compile(r"«[A-Z]+_\d+»")


def _strip_unresolved_tokens(text: str) -> str:
    """Replace any unresolved «TYPE_N» sentinel with a neutral placeholder."""
    return _LEFTOVER_TOKEN_RE.sub("[ẩn]", text)


# ── Result dataclass ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class NarrativeResult:
    text: str
    fallback: bool = False
    model: str = ""
    claims_validated: bool = True
    ungrounded_claims: list[str] = field(default_factory=list)


# ── R4 anomaly fact-pack builder ────────────────────────────────────────────

def build_anomaly_fact_pack(
    *,
    run_id: str,
    gap_result: dict,
    logic_result: dict,
    unissued_result: dict,
    detect_config: dict | None = None,
) -> dict:
    """Build finance_narrative.v1 fact-pack for R4 (detect_anomalies output)."""
    gap_flagged = gap_result.get("total_flagged", 0)
    logic_flagged = logic_result.get("total_flagged", 0)
    unissued_flagged = unissued_result.get("total_flagged", 0)
    anomaly_count = gap_flagged + logic_flagged + unissued_flagged

    top_items: list[dict] = []
    for label, res in [("gap", gap_result), ("logic", logic_result), ("unissued", unissued_result)]:
        if res.get("total_flagged", 0) > 0:
            top_items.append({
                "detector": label,
                "count": res.get("total_flagged", 0),
                "summary": res.get("summary", ""),
            })

    thresholds = {"warn": 5, "error": 20}
    if detect_config:
        thresholds = detect_config.get("severity_thresholds", thresholds)

    return {
        "facts_version": "finance_narrative.v1",
        "run_id": run_id,
        "totals": {
            "gap_flagged": gap_flagged,
            "logic_flagged": logic_flagged,
            "unissued_flagged": unissued_flagged,
            "anomaly_count": anomaly_count,
        },
        "top_items": top_items[:_TOP_N],
        "thresholds": thresholds,
        "allowed_recommendations": [
            "review_gap_items",
            "verify_source_export",
            "investigate_logic_errors",
            "request_invoice_resubmission",
        ],
    }


# ── R5 report fact-pack builder ─────────────────────────────────────────────

def build_report_fact_pack(
    *,
    run_id: str,
    recon_result: dict,
    detect_facts: dict | None = None,
) -> dict:
    """Build finance_narrative.v1 fact-pack for R5 (reconcile/report output)."""
    row_count = recon_result.get("row_count", 0)

    anomaly_count = 0
    if detect_facts:
        anomaly_count = detect_facts.get("totals", {}).get("anomaly_count", 0)

    top_items: list[dict] = []
    if detect_facts and detect_facts.get("top_items"):
        top_items = detect_facts["top_items"][:_TOP_N]

    return {
        "facts_version": "finance_narrative.v1",
        "run_id": run_id,
        "totals": {
            "delta_amount": 0,
            "anomaly_count": anomaly_count,
            "row_count": row_count,
        },
        "top_items": top_items,
        "thresholds": {"warn": 5, "error": 20},
        "allowed_recommendations": [
            "review_reconciliation_gaps",
            "verify_source_export",
            "escalate_large_deltas",
        ],
    }


# ── R6 approval fact-pack builder (existing) ────────────────────────────────

def build_approval_fact_pack(
    *,
    run_id: str,
    step_id: str,
    approval_payload: dict,
    policy_decision: dict | None = None,
    detect_facts: dict | None = None,
    recon_facts: dict | None = None,
) -> dict:
    """Build finance_narrative.v1 fact-pack for approval context."""
    facts: dict = {
        "facts_version": "finance_narrative.v1",
        "feature": "r6_approval",
        "run_id": run_id,
        "step_id": step_id,
        "policy_name": approval_payload.get("policy_name", ""),
        "effect": approval_payload.get("effect", ""),
        "reason": approval_payload.get("reason", ""),
        "summary": approval_payload.get("summary", ""),
        "allowed_recommendations": [
            "approve_with_conditions",
            "reject_due_to_risk",
            "request_more_info",
        ],
    }
    if detect_facts:
        facts["totals"] = detect_facts.get("totals")
        facts["top_items"] = detect_facts.get("top_items")
        facts["thresholds"] = detect_facts.get("thresholds")
    if recon_facts:
        facts["recon_totals"] = recon_facts.get("totals")
        facts["recon_mismatches"] = recon_facts.get("mismatches")
    if policy_decision:
        facts["policy_version"] = policy_decision.get("policy_version", "")
    return facts


# ── Deterministic fallbacks ─────────────────────────────────────────────────

def _deterministic_summary(fact_pack: dict, feature: str) -> str:
    """Vietnamese template-based summary — no LLM needed."""
    totals = fact_pack.get("totals", {})
    run_id = fact_pack.get("run_id", "")
    top_items = fact_pack.get("top_items", [])

    if feature == "r4_anomaly":
        count = totals.get("anomaly_count", 0)
        parts = [f"Run {run_id}: {count} bất thường được phát hiện."]
        if totals.get("gap_flagged"):
            parts.append(f"Lệch số liệu: {totals['gap_flagged']}.")
        if totals.get("logic_flagged"):
            parts.append(f"Lỗi logic: {totals['logic_flagged']}.")
        if totals.get("unissued_flagged"):
            parts.append(f"Hoá đơn chưa phát hành: {totals['unissued_flagged']}.")
        if top_items:
            details = "; ".join(
                f"{it.get('detector', '')}: {it.get('count', 0)}" for it in top_items[:3]
            )
            parts.append(f"Top mục: {details}.")
        return " ".join(parts)

    if feature == "r5_summary":
        row_count = totals.get("row_count", 0)
        anomaly_count = totals.get("anomaly_count", 0)
        parts = [f"Run {run_id}: Đối soát {row_count} dòng, {anomaly_count} bất thường."]
        if top_items:
            details = "; ".join(
                f"{it.get('detector', '')}: {it.get('count', 0)}" for it in top_items[:3]
            )
            parts.append(f"Top mục: {details}.")
        return " ".join(parts)

    # r6_approval fallback
    parts = []
    if fact_pack.get("policy_name"):
        parts.append(f"Chính sách: {fact_pack['policy_name']}")
    if fact_pack.get("effect"):
        parts.append(f"Kết quả: {fact_pack['effect']}")
    if fact_pack.get("reason"):
        parts.append(f"Lý do: {fact_pack['reason']}")
    if totals:
        parts.append(f"Tổng phát hiện: {totals}")
    return ". ".join(parts) if parts else fact_pack.get("summary", "Cần duyệt.")


# ── System prompts ──────────────────────────────────────────────────────────

_SYSTEM_PROMPTS = {
    "r4_anomaly": (
        "Bạn là trợ lý tài chính chuyên tóm tắt kết quả kiểm tra thuế bằng tiếng Việt. "
        "Chỉ sử dụng số liệu có trong fact-pack được cung cấp. "
        "KHÔNG bịa số liệu. Giữ ngắn gọn, dưới 200 từ."
    ),
    "r5_summary": (
        "Bạn là trợ lý tài chính chuyên tóm tắt kết quả đối soát thuế bằng tiếng Việt. "
        "Chỉ sử dụng số liệu có trong fact-pack được cung cấp. "
        "KHÔNG bịa số liệu. Giữ ngắn gọn, dưới 200 từ."
    ),
    "r6_approval": (
        "You are a finance operations assistant. Given structured facts about an "
        "approval request, produce a concise Vietnamese summary (2-4 sentences) that "
        "helps the approver understand the context. Include: what triggered the approval, "
        "key numbers, and risk level. Do NOT make a recommendation — only summarize facts. "
        "Output plain text, no markdown."
    ),
}


# ── LLM narrative caller ────────────────────────────────────────────────────

def generate_narrative(
    *,
    fact_pack: dict,
    feature: str,
    run_id: str,
    step_id: str,
    store: Any = None,
    tenant_id: str = "synthetic",
    domain: str = "finance",
    locale: str = "vi",
) -> NarrativeResult:
    """Generate narrative from fact-pack via LLM with grounding validation.

    Idempotent: checks audit_events for existing narrative before calling LLM.
    Falls back to deterministic summary on grounding failure or LLM unavailability.
    """
    # ── Idempotency: check existing audit event ──
    if store:
        event_type = f"ai.narrative.{feature}"
        existing = store.list_audit_for_run(run_id, limit=100)
        for evt in existing:
            if evt.get("event_type") == event_type:
                payload = evt.get("payload_json") or evt.get("payload") or {}
                if isinstance(payload, str):
                    payload = json.loads(payload)
                return NarrativeResult(
                    text=payload.get("text", ""),
                    fallback=payload.get("fallback", False),
                    model=payload.get("model", "cached"),
                    claims_validated=True,
                )

    # ── G1: redact fact-pack BEFORE building the prompt ──
    # Identity (tên KH/công ty, MST/CCCD, số HĐ) must never reach the LLM.
    # We send the REDACTED fact_pack and keep the token_map to restore real
    # values in the model's response (G5). Amounts stay real per finance policy
    # (preserve_deidentified_amounts). Fail-closed: if no policy is registered
    # for (domain, feature) we refuse to send raw identity to the LLM.
    redactor = None
    token_map = None
    prompt_fact_pack = fact_pack
    try:
        from .redactor import PolicyRegistry, Redactor
        policy = PolicyRegistry.get_instance().get(domain, feature)
        redactor = Redactor()
        redacted, token_map = redactor.redact(fact_pack, policy)
        prompt_fact_pack = redacted
    except Exception as exc:
        # Fail-closed for the identity-bearing path: if redaction is unavailable
        # we fall back to the deterministic (local) summary rather than leaking
        # raw identity to the LLM.
        logger.warning(
            "Redaction unavailable for narrative %s/%s (%s); using deterministic fallback",
            run_id, feature, exc,
        )
        text = _deterministic_summary(fact_pack, feature)
        return NarrativeResult(text=text, fallback=True, model="deterministic")

    # ── Build prompt (uses REDACTED fact-pack) ──
    system_prompt = _SYSTEM_PROMPTS.get(feature, _SYSTEM_PROMPTS["r4_anomaly"])
    user_prompt = (
        f"Dựa trên fact-pack sau, viết tóm tắt tiếng Việt:\n\n"
        f"```json\n{json.dumps(prompt_fact_pack, ensure_ascii=False, indent=2)}\n```\n\n"
        f"Yêu cầu: chỉ dùng số liệu trong fact-pack, không bịa thêm."
    )

    # ── Call LLM ──
    try:
        svc = LLMService()
        resp: LLMResponse = svc.complete(
            feature=feature,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_tier="light",
            metadata={
                "tenant_id": tenant_id,
                "domain": domain,
                "run_id": run_id,
                "dataset_kind": "synthetic",
                "redaction_policy_key": f"{domain}/{feature}",
                "redaction_applied": True,
            },
            idempotency_key=f"narrative:{run_id}:{step_id}:{feature}",
        )
    except (LLMUnavailableError, Exception) as exc:
        logger.warning("LLM unavailable for narrative %s/%s: %s", run_id, feature, exc)
        text = _deterministic_summary(fact_pack, feature)
        return NarrativeResult(text=text, fallback=True, model="deterministic")

    # ── G5: restore real identity in the LLM output via the token map ──
    # The model produced tokens (e.g. «NAME_1») where identity was masked; we
    # unredact so the user sees real values and never a raw sentinel. We do this
    # BEFORE grounding so the «TYPE_N» index digits don't register as spurious
    # numeric claims. Any leftover token with no mapping is scrubbed to a neutral
    # placeholder so «TYPE_N» sentinels never leak to the user.
    final_text = resp.text
    if redactor is not None and token_map is not None:
        final_text = redactor.unredact(final_text, token_map)
        leftover = redactor.validate_no_leftover_tokens(final_text)
        if leftover:
            logger.warning(
                "Narrative %s/%s had %d unresolved redaction tokens; sanitising",
                run_id, feature, len(leftover),
            )
            final_text = _strip_unresolved_tokens(final_text)

    # ── Grounding validation (R4/R5 only) ──
    # Verify numeric claims against the ORIGINAL fact-pack. We ground the model's
    # RAW output with all redaction sentinels stripped, so neither the «TYPE_N»
    # token index digits nor the digits inside restored identity (e.g. an MST)
    # register as spurious numeric claims. Amounts are real in both the original
    # and redacted fact-packs, so grounding the model's own numbers is exact.
    if feature in ("r4_anomaly", "r5_summary"):
        from .eval.grounding import extract_atomic_claims, verify_against_fact_pack

        grounding_text = _strip_unresolved_tokens(resp.text)
        claims = extract_atomic_claims(grounding_text)
        verification = verify_against_fact_pack(claims, fact_pack)

        if verification.ungrounded:
            ungrounded_strs = [f"{c.kind}={c.value}" for c in verification.ungrounded]
            logger.warning("Narrative grounding failed (%d ungrounded): %s",
                           len(verification.ungrounded), ungrounded_strs)
            text = _deterministic_summary(fact_pack, feature)
            return NarrativeResult(
                text=text, fallback=True, model=resp.model,
                claims_validated=False, ungrounded_claims=ungrounded_strs,
            )

    return NarrativeResult(text=final_text, model=resp.model)
