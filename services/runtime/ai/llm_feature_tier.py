"""Per-feature default routing tier (``feature → 'light'|'standard'|'heavy'``).

Pure data, split out of :mod:`services.runtime.ai.llm_service` so that file stays
inside the 500-LOC code-health budget (it sat exactly at the ceiling). The map is
the DEFAULT when a call passes ``model_tier='auto'``; it is overridable per tenant
via the ``llm.feature_tier.<feature>`` tenant_config key (sot-closeout A1 / R-16).

``llm_service`` re-exports this as ``_FEATURE_TIER`` for back-compat, so existing
imports (and tests) keep working unchanged.
"""
from __future__ import annotations

FEATURE_TIER: dict[str, str] = {
    "explain": "light",
    "summary": "light",
    "narrative": "light",
    # W4 pure-LLM personas: classification is a short, cheap call → light tier
    # (per-tenant overridable via llm.feature_tier.classify). summarize/extract
    # reuse the existing "summary"/"narrative" light entries.
    "classify": "light",
    "map_columns": "light",
    "draft_workflow": "standard",
    "suggest_config": "standard",
    "analyze_requirement": "standard",
    "parse_directive": "light",
    "chat": "standard",
    "analyze_data": "light",
    "generate_skeleton": "standard",
    "extract_fields": "standard",
    # KB derived knowledge (spec kb-policy-chatbot T-17, ADR-0055): one short
    # forced-tool extraction per document section at ingest. Light tier —
    # correctness comes from the deterministic publish gate, not model strength,
    # so a bigger model buys recall only. Overridable via llm.feature_tier.kb_derive.
    "kb_derive": "light",
    # Optional end-of-run narrative (spec teach-recorded-workflow-e2e R-14): a short
    # sentence over a deterministic table; the verifier, not the model, makes it right.
    "run.summary": "light",
}

__all__ = ["FEATURE_TIER"]
