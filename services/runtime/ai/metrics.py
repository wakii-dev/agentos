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
# Every structured call on openai_compat, by HOW it was asked (ADR-0092): ``mode`` =
# ``json_schema`` (response_format, endpoint-enforced) | ``tool`` (forced tool call +
# TD-0310 recovery); ``outcome`` = ok | recovered (tool only) | failed (tool only) |
# unparseable | truncated (finish_reason=length) | schema_mismatch (json_schema only:
# the endpoint returned JSON its own schema rejects ⇒ dropped, never passed on as valid).
STRUCTURED_OUTPUT = Counter(
    "agentos_llm_structured_output_total",
    "Structured LLM outputs on openai_compat, by request mode and outcome (ADR-0092)",
    ["feature", "mode", "outcome"],
)

# ── Identifier grounding of generated text (#2570) ──────────────────────────
# ``llm_generate`` with ``ground_identifiers`` replaced the model's text by the fixed
# fallback because it carried a number/code the model was not given. ``kind`` ∈
# digits | code — bounded by construction. Rate = this / ``llm_requests_total``.
LLM_UNGROUNDED = Counter(
    "agentos_llm_ungrounded_total",
    "llm_generate outputs replaced by the fallback: identifier not in the input data (#2570)",
    ["feature", "kind"],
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

# ── KB answer-path series ported from v2 (spec kb-v2-port T-3 / R-22) ──────────
# v2 (``frt-aix-bo`` @ ``a51e47ba``) declared these INLINE in the ``ai/kb_*`` module
# that emits each one; in v3 each is declared ONCE here and the ported module only
# imports it (a second declaration raises ``Duplicated timeseries``). Label values
# are closed sets owned by the emitting module — never tenant, question or answer text.
KB_ADDRESS_PASS = Counter(  # owner: ai/kb_address (R-9)
    "agentos_kb_address_total",
    "Reader-address normalisation passes over a KB answer body, by outcome",
    ["outcome"],
)
KB_ADDRESS_AMBIGUOUS = Counter(  # owner: ai/kb_address
    "agentos_kb_address_ambiguous_total",
    "Ambiguous self/other-references left untouched by the address pass, by word",
    ["pronoun"],
)
KB_CATEGORY_CLASSIFY = Counter(  # owner: ai/kb_category_classify
    "agentos_kb_category_classify_total",
    "Category-suggestion attempts, by what the classifier did",
    ["result"],
)
KB_CELL_COORDS = Counter(  # owner: ai/kb_cell_coords
    "agentos_kb_cell_coords_total",
    "Spreadsheet cell coordinates scrubbed from a composed KB answer",
    ["action"],
)
KB_CONDITION_AUDIT = Counter(  # owner: ai/kb_condition_audit
    "agentos_kb_condition_audit_total",
    "Missing-condition audits over a verified KB answer, by what the audit did",
    ["result"],
)
KB_CONTACT_BASIS = Counter(  # owner: ai/kb_contact
    "agentos_kb_contact_basis_total",
    "KB owner-contact resolutions by the BASIS the contact was resolved from "
    "(R-14: a contact is never inferred from an un-cited passage)",
    ["basis"],
)
KB_DISPLAY_FRAME_STRIP = Counter(  # owner: ai/kb_display
    "agentos_kb_display_frame_strip_total",
    "Model-written frame lines removed at the KB display stage, by action",
    ["action"],
)
KB_REWRITE_STANDALONE = Counter(  # owner: ai/kb_rewrite_standalone
    "agentos_kb_rewrite_standalone_total",
    "Frame removed from a resolved KB question, by which edge carried it",
    ["part"],
)
KB_SALVAGE_OUTCOME = Counter(  # owner: ai/kb_verify_salvage (claim prune, R-7)
    "agentos_kb_salvage_outcome_total",
    "Claim-graph prune decisions over a failed KB verification (R-7)",
    ["outcome", "mode"],
)
KB_CLARIFY = Counter(  # owner: ai/kb_clarify (kb-role-clarify R-6)
    "agentos_kb_clarify_total",
    "R-31 branch decisions: asked back (same_document | cross_document), narrowed, or "
    "candidates dropped as not a case (not_a_case_title | not_a_case_subset, #2839)",
    ["kind"],
)
KB_CONFLICT_GATE = Counter(  # owner: knowledge/conflict_gate (kb-role-clarify R-4/R-6)
    "agentos_kb_conflict_gate_total",
    "Conflict-gate verdicts per turn (blocked | not_in_evidence | clear)",
    ["outcome"],
)
KB_SHORTHAND_SOURCE = Counter(  # owner: ai/kb_query_norm
    "agentos_kb_shorthand_source_total",
    "KB query normalisations by dictionary source (db | fallback)",
    ["source"],
)
KB_VERIFY_OFFENCE = Counter(  # owner: ai/kb_verify_subject (kb-role-clarify R-6)
    "agentos_kb_verify_offence_total",
    "Whole-answer verification failures, by the reason that decided them",
    ["code"],
)
KB_TURN_OUTCOME = Counter(  # owner: ai/kb_turn_outcome
    "agentos_kb_turn_outcome_total",
    "KB turns by terminal outcome (an aborted turn is COUNTED, not lost)",
    ["outcome"],
)
KB_TURN_OUTCOME_LOST = Counter(  # owner: ai/kb_turn_outcome
    "agentos_kb_turn_outcome_lost_total",
    "KB turns whose terminal outcome could not be persisted (R-6 audit gap)",
)
KB_CHAT_SWITCH_STATE = Gauge(  # owner: knowledge/kb_chat_switch (R-40, D-18)
    "agentos_kb_chat_switch_state",
    "KB chatbot kill switch as last read per tenant (1 = answering, 0 = paused)",
    ["tenant"],
)
KB_CHAT_PAUSED_TURNS = Counter(  # owner: knowledge/kb_chat_switch (R-40, D-18)
    "agentos_kb_chat_paused_turns_total",
    "KB turns stopped by the kill switch (or its fail-closed read), by channel",
    ["surface"],
)
KB_CHAT_SWITCH_ERRORS = Counter(  # owner: knowledge/kb_chat_switch (R-40, D-18)
    "agentos_kb_chat_switch_errors_total",
    "KB turns paused FAIL-CLOSED because the switch was unreadable or missing",
    ["reason"],
)
# KB model-endpoint health (kb-learning-loop R-6). ``component`` ∈
# ``knowledge.component_health.COMPONENTS``; ``outcome`` ∈ its ``STATUSES`` — both
# closed sets, never a URL/host/tenant.
KB_COMPONENT_HEALTHY = Gauge(  # owner: knowledge/component_health (R-6)
    "agentos_kb_component_healthy",
    "KB model endpoint health as last observed (1 = ok/off, 0 = degraded/misconfigured)",
    ["component"],
)
KB_COMPONENT_PROBE = Counter(  # owner: knowledge/component_health (R-6)
    "agentos_kb_component_probe_total",
    "KB model endpoint health probes, by component and resulting status",
    ["component", "outcome"],
)
KB_COMPONENT_PROBE_SECONDS = Histogram(  # owner: knowledge/component_health (R-6)
    "agentos_kb_component_probe_seconds",
    "Latency of one KB model endpoint health probe call",
    ["component"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)
# kb-learning-loop R-2: refused KB questions by deterministic cause group. ``group`` ∈
# ``kb_unanswered_groups.group_codes()`` (closed, data-defined) + ``undiagnosed`` when
# the diagnosis itself could not be built — never a tenant or any text.
KB_UNANSWERED = Counter(  # owner: ai/kb_unanswered_diagnosis (R-2)
    "agentos_kb_unanswered_total",
    "KB backlog rows written, by diagnosed cause group",
    ["group"],
)
# TD-2290: tenant-vocabulary faults (fail-closed to "mask as before", so only visible
# here). ``stage`` ∈ index | backfill | read | cache | invalidate.
KB_TENANT_VOCABULARY_ERRORS = Counter(  # owner: knowledge/tenant_vocabulary (R-9)
    "agentos_kb_tenant_vocabulary_errors_total",
    "Tenant vocabulary faults that fell back to masking, by stage",
    ["stage"],
)
RUN_FORM_OPTIONS = Counter(  # owner: api/_run_form_options (run-form-options-datepicker R-3)
    "agentos_run_form_options_total",
    "Run-form inputs whose choices were read from a tool (loaded | failed), or requests "
    "of a form that declares no source (no_source)",
    ["outcome"],
)
# #2327 H-28: the Presidio/spaCy build at process start. ``outcome`` ∈ ready | unavailable
# (latched by ``_engine``) | error (an unexpected fault — the lazy path still retries).
NER_PREWARM = Counter(  # owner: ai/redactor_ner
    "agentos_ner_prewarm_total",
    "NER engine builds at process start (api lifespan, worker prewarm), by outcome",
    ["outcome"],
)
