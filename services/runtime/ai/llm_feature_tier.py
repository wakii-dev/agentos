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
    # KB chat run recap (spec kb-chat-run-recap): ≤ 3 sentences over a capped fact pack; a
    # deterministic verifier + closed action set make it right, not model strength.
    "run.recap": "light",
    # Intent slot filling IR-7 (spec capability-registry-orchestrator R-9): one forced tool
    # call AFTER the label is chosen; every value is schema-checked and must appear in the
    # turn (``intent/slot_model.py``), so the light tier is enough.
    "intent.slot_fill": "light",
}

#: Per-tenant OPT-IN to a DEDICATED routing tier (ADR-0084), as data:
#: ``feature → (tier, KB setting key listing the opted-in tenants)``. A tenant listed in
#: the setting has that feature routed to ``tier`` (whose provider/model come only from
#: ``LLM_*_<TIER>`` env, :mod:`services.api.config_llm`); every other tenant and every
#: other feature keep their normal tier. The setting is DB-backed, audited and edited in
#: the admin "Kho văn bản" panel (``kb_settings_store``) — no redeploy to switch back.
#: Only ``kb_derive`` (FAQ generation) may leave the self-hosted tiers, per B 2026-10-22.
FEATURE_OPT_IN_TIER: dict[str, tuple[str, str]] = {
    "kb_derive": ("faq", "kb.faq.faq_tier_tenants"),
}


def opt_in_tier(feature: str, tenant_id: str | None) -> str | None:
    """The dedicated tier ``tenant_id`` opted ``feature`` into, else ``None``.

    The effective setting uses the configured seed when no stored value can be read.
    Without an opt-in in that value, the caller keeps its default tier."""
    entry = FEATURE_OPT_IN_TIER.get(feature)
    if entry is None or not tenant_id:
        return None
    tier, setting_key = entry
    from services.runtime.kb_settings_store import effective, tenant_list

    return tier if tenant_id in tenant_list(effective(setting_key)) else None


#: Tiers reachable ONLY through :func:`opt_in_tier` (never by naming them).
OPT_IN_TIERS: frozenset[str] = frozenset(tier for tier, _ in FEATURE_OPT_IN_TIER.values())


class OptInRouteError(ValueError):
    """A call resolved to an opt-in tier by a route ADR-0084 does not allow. A
    ``ValueError`` so a per-section caller (``faq_gen``) records it as that section's
    error; nothing is sent to any model."""


def check_opt_in_route(tier: str, model_tier: str, metadata: dict | None) -> None:
    """Refuse every way into an opt-in tier except the one ADR-0084 approved.

    The tier must come from the per-tenant opt-in of the feature (``model_tier='auto'``),
    never from a caller naming it (a workflow ``llm_generate`` op takes ``model_tier``
    and ``feature`` from user-authored params), and the call must have gone through the
    redacting gateway (:func:`services.runtime.ai.gateway.call_tool` stamps
    ``redaction_policy_key`` after the caller's metadata, so it cannot be supplied by
    hand) — PII is masked before text leaves the self-hosted tiers."""
    if tier not in OPT_IN_TIERS:
        return
    if model_tier != "auto":
        raise OptInRouteError(
            f"LLM tier '{tier}' is reachable only by the per-tenant opt-in, not by name")
    if not (metadata or {}).get("redaction_policy_key"):
        raise OptInRouteError(
            f"LLM tier '{tier}' needs a call through the redacting gateway (call_tool)")


__all__ = ["FEATURE_OPT_IN_TIER", "FEATURE_TIER", "OPT_IN_TIERS", "OptInRouteError",
           "check_opt_in_route", "opt_in_tier"]
