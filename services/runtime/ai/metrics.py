"""Prometheus metrics for LLM observability."""
from prometheus_client import Counter, Gauge, Histogram

LLM_REQUESTS = Counter(
    "llm_requests_total",
    "Total LLM API calls",
    ["feature", "model", "status"],
)
LLM_LATENCY = Histogram(
    "llm_latency_seconds",
    "LLM call latency",
    ["feature", "model"],
    buckets=[0.5, 1, 2, 5, 10, 20, 30, 60],
)
BREAKER_STATE = Gauge(
    "llm_breaker_open",
    "Circuit breaker state (1=open, 0=closed)",
    ["tenant_id"],
)

# ── Gateway-level observability (cost + compliance) ──────────────────────────
LLM_COST_USD = Counter(
    "llm_cost_usd_total",
    "Estimated LLM spend in USD",
    ["feature", "tenant_id", "model"],
)
LLM_TOKENS = Counter(
    "llm_tokens_total",
    "LLM tokens consumed",
    ["feature", "tenant_id", "direction"],  # direction: input | output
)
LLM_REDACTED_TOKENS = Counter(
    "llm_redacted_tokens_total",
    "Identity tokens masked before an LLM call (PII redaction)",
    ["feature", "tenant_id"],
)
LLM_LEFTOVER_BLOCKED = Counter(
    "llm_leftover_sentinel_total",
    "LLM responses carrying an unrestorable redaction sentinel (fail-closed)",
    ["feature", "tenant_id"],
)

# ── Structured-output recovery on openai_compat (TD-0310) ────────────────────
# A forced tool_choice is best-effort on ollama: a large/nested schema often
# returns an empty assistant turn (no tool_calls). The gateway recovers the
# structured output WITHOUT routing to Anthropic (ADR-0057); this counts each
# recovery stage so a rising ``failed`` series surfaces a schema regression.
# ``stage`` ∈ content_json (parsed from the message content) | retry (one
# schema-in-prompt retry) | failed (both exhausted → caller keeps None).
STRUCTURED_OUTPUT_FALLBACK = Counter(
    "agentos_llm_structured_output_fallback_total",
    "Forced-tool structured-output recoveries on openai_compat, by stage (TD-0310)",
    ["feature", "stage"],
)

# ── Reasoning-channel leak (AD-6, spec v3-teach-byot) ───────────────────────
# A self-hosted reasoning model can emit its channel control tokens into the
# visible ``message.content`` (observed: ``<|channel>thought … <channel|>`` in a
# persisted chat turn). The gateway strips them in ONE place
# (``llm_thinking_markers``); this counts each stripped marker so an endpoint or
# model that STARTS leaking is visible instead of silently papered over.
# ``path`` ∈ {blocking, stream} — bounded by construction.
LLM_THINKING_MARKERS_STRIPPED = Counter(
    "agentos_llm_thinking_markers_stripped_total",
    "Model reasoning-channel markers removed from visible text, by provider path",
    ["path"],
)

# ── Content-safety guard (spec llm-guardrails R-10) ─────────────────────────
# Every guard decision (input + output) is counted so the admin dashboard can
# show block rates by surface/category and so an error spike pages. Label
# cardinality is bounded BY CONSTRUCTION: ``surface`` ∈ the fixed set of
# conversational surfaces (kb | teams_chat | chat_worker | …), ``direction`` ∈
# {input, output}, ``category`` ∈ the 9 policy groups (+ none), ``action`` ∈
# {allow, block, escalate}, ``code`` ∈ exception class names / "parse_error".
# NEVER the message text or a tenant id (unbounded / PII).
GUARD_DECISIONS = Counter(
    "agentos_guard_decision_total",
    "Content-guard decisions by surface, direction, category and action",
    ["surface", "direction", "category", "action"],
)
GUARD_SECONDS = Histogram(
    "agentos_guard_seconds",
    "Wall time of one guard check (fast-path/cache/model), by direction",
    ["direction"],
    buckets=[0.001, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10],
)
GUARD_ERRORS = Counter(
    "agentos_guard_errors_total",
    "Guard checks that failed (endpoint/parse error → fail-closed), by code",
    ["code"],
)

# ── Decision tier (ADR-0049; spec R-13/R-15/R-16) ───────────────────────────
# A decision call is an EXTERNAL http call to the self-hosted logprobs endpoint,
# so it needs its own latency histogram + error counter (code-health:
# "every external API call MUST have latency metric + error counter"). It cannot
# reuse LLM_LATENCY/LLM_REQUESTS because those are keyed by ``model`` and fed by
# the generation gateway; a decision call never goes through ``LLMService``.
#
# Label cardinality is bounded by construction: ``feature`` ∈ the fixed set of
# decision call sites (evidence_gate | intent_router | …), ``code`` ∈ exception
# class names / a small set of protocol failures. Never tenant or question text.
DECISION_LATENCY = Histogram(
    "agentos_llm_decision_seconds",
    "Latency of one decision-tier (logprobs) call",
    ["feature"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
)
DECISION_ERRORS = Counter(
    "agentos_llm_decision_errors_total",
    "Decision-tier calls that failed, by call site and error code",
    ["feature", "code"],
)
DECISION_CALLS = Counter(
    "agentops_llm_decision_total",
    "Decision-tier calls by call site and outcome",
    ["feature", "status"],  # status: ok | error | degraded
)
