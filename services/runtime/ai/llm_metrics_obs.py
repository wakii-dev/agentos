"""LLM invocation metrics + per-call cost/token/latency observability.

Extracted from ``llm_service`` (500-LOC guardrail). Re-exported there so
``get_invocation_stats`` / ``_LLM_INVOCATION_COUNT`` / ``_metrics_lock`` and the
``svc._bump_metric`` / ``svc._observe_call`` references in ``llm_streaming`` keep
resolving unchanged. Provider-agnostic: called identically for anthropic and
openai_compat calls (the single door measures every provider).
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)

_metrics_lock = threading.Lock()
_LLM_INVOCATION_COUNT: dict[tuple[str, str, str], int] = {}


def get_invocation_stats() -> dict[tuple[str, str, str], int]:
    with _metrics_lock:
        return dict(_LLM_INVOCATION_COUNT)


def _bump_metric(feature: str, model: str, status: str) -> None:
    key = (feature, model, status)
    with _metrics_lock:
        _LLM_INVOCATION_COUNT[key] = _LLM_INVOCATION_COUNT.get(key, 0) + 1
    try:
        from .metrics import LLM_REQUESTS
        LLM_REQUESTS.labels(feature=feature, model=model, status=status).inc()
    except Exception:
        pass


def _observe_call(feature: str, tenant_id: str, model: str, usage: dict,
                  cost_usd: float, latency_ms: float) -> None:
    """Cost + token + latency metrics and one structured log line per SUCCESSFUL
    call. Lives here (the single door to the model) so every caller — text or tool,
    gateway or specialized, anthropic or openai_compat — is measured. Best-effort:
    never breaks the call."""
    tid = tenant_id or "__default__"
    try:
        from .metrics import LLM_COST_USD, LLM_LATENCY, LLM_TOKENS
        LLM_LATENCY.labels(feature=feature, model=model).observe(latency_ms / 1000)
        if cost_usd:
            LLM_COST_USD.labels(feature=feature, tenant_id=tid, model=model or "?").inc(cost_usd)
        LLM_TOKENS.labels(feature=feature, tenant_id=tid, direction="input").inc(usage.get("input_tokens", 0))
        LLM_TOKENS.labels(feature=feature, tenant_id=tid, direction="output").inc(usage.get("output_tokens", 0))
    except Exception:
        pass
    logger.info(
        "llm.call feature=%s tenant=%s model=%s latency_ms=%.0f tokens_in=%d tokens_out=%d cost_usd=%.6f",
        feature, tid, model or "?", latency_ms,
        usage.get("input_tokens", 0), usage.get("output_tokens", 0), cost_usd,
    )


__all__ = [
    "_metrics_lock", "_LLM_INVOCATION_COUNT", "get_invocation_stats",
    "_bump_metric", "_observe_call",
]
