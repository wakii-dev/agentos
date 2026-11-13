"""Audit persistence + OTel span attributes for AI invocations (D0.3)."""
from __future__ import annotations

import logging
import uuid

from opentelemetry import trace

from services.time_utils import utc_now_iso

logger = logging.getLogger(__name__)

# OTel GenAI semantic convention attribute keys
_OTEL_ATTRS = {
    "gen_ai.system": "anthropic",
    "gen_ai.operation.name": "chat",
}


def record_ai_invocation(
    *,
    feature: str,
    model: str,
    model_tier: str,
    input_tokens: int,
    output_tokens: int,
    cost_usd: float = 0.0,
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
    latency_ms: int,
    status: str,
    error_code: str | None = None,
    fallback: bool = False,
    redaction_policy_key: str | None = None,
    redaction_applied: bool = False,
    idempotency_key: str | None = None,
    metadata: dict | None = None,
) -> None:
    """Persist to ai_invocations + emit OTel span attributes.

    Audit failure must NEVER crash the LLM call — warn and continue.
    """
    try:
        _do_record(
            feature=feature,
            model=model,
            model_tier=model_tier,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            cache_read_tokens=cache_read_tokens,
            cache_creation_tokens=cache_creation_tokens,
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
            fallback=fallback,
            redaction_policy_key=redaction_policy_key,
            redaction_applied=redaction_applied,
            idempotency_key=idempotency_key,
            metadata=metadata,
        )
    except Exception:
        logger.warning("ai_audit: failed to record invocation", exc_info=True)


def _do_record(
    *,
    feature: str,
    model: str,
    model_tier: str,
    input_tokens: int,
    output_tokens: int,
    cost_usd: float,
    cache_read_tokens: int,
    cache_creation_tokens: int,
    latency_ms: int,
    status: str,
    error_code: str | None,
    fallback: bool,
    redaction_policy_key: str | None,
    redaction_applied: bool,
    idempotency_key: str | None,
    metadata: dict | None,
) -> None:
    meta = metadata or {}
    tenant_id = meta.get("tenant_id") or "synthetic"
    domain = meta.get("domain")
    actor = meta.get("actor")
    run_id = meta.get("run_id")
    template_id = meta.get("template_id")
    request_hash = meta.get("request_hash")
    response_hash = meta.get("response_hash")
    provider = meta.get("provider")
    step_id = meta.get("step_id")
    skill_id = meta.get("skill_id")
    preflight_input_tokens = meta.get("preflight_input_tokens")
    max_input_tokens = meta.get("max_input_tokens")
    usage_unavailable = not bool(input_tokens or output_tokens)

    invocation_id = f"ai_{uuid.uuid4().hex[:16]}"
    now = utc_now_iso()

    # ── OTel span attributes (GenAI semantic conventions) ───────────────
    span = trace.get_current_span()
    if span.is_recording():
        span.set_attributes({
            "gen_ai.system": "anthropic",
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": model,
            "gen_ai.response.model": model,
            "gen_ai.usage.input_tokens": input_tokens,
            "gen_ai.usage.output_tokens": output_tokens,
            "gen_ai.usage.cost_usd": cost_usd,
        })

    # ── DB persistence ──────────────────────────────────────────────────
    from services.runtime.store import Store

    store = Store()
    with store._conn() as conn:
        store._exec(
            conn,
            "INSERT INTO ai_invocations "
            "(invocation_id, tenant_id, domain, actor, feature, model, model_tier, "
            "input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens, "
            "latency_ms, status, error_code, fallback, redaction_policy_key, "
            "redaction_applied, idempotency_key, run_id, template_id, "
            "request_hash, response_hash, provider, cost_usd, step_id, skill_id, "
            "preflight_input_tokens, max_input_tokens, usage_unavailable, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                invocation_id, tenant_id, domain, actor, feature, model, model_tier,
                input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens,
                latency_ms, status, error_code, fallback, redaction_policy_key,
                redaction_applied, idempotency_key, run_id, template_id,
                request_hash, response_hash, provider, cost_usd, step_id, skill_id,
                preflight_input_tokens, max_input_tokens, usage_unavailable, now,
            ),
        )
