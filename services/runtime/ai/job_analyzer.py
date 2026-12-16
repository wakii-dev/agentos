"""G2 — AI Job Analyzer: extract structured analysis from requirement documents.

Pipeline: REDACT → INJECTION_DEFENSE → LLM tool_use → OUTPUT_VALIDATE → return
Mock mode: LLM_MOCK=1 env var bypasses real LLM with keyword heuristic.
"""
from __future__ import annotations

import logging
from typing import Any

from .analysis_confidence import apply_grounded_confidence
from ._analysis_grounding import ground_analysis
from ._job_analyzer_schema_parts import (
    BUSINESS_RULE_ITEM_SCHEMA, DATA_SOURCE_ITEM_SCHEMA, HUMAN_GATE_ITEM_SCHEMA,
    NOTIFY_PROPERTY, OPERATION_ITEM_SCHEMA, SYSTEM_ACTIONS_PROPERTY,
)
from ._job_analyzer_output import normalize_analysis_output, repair_shape
from ._job_analyzer_prompt import SYSTEM_PROMPT as _SYSTEM_PROMPT
from .injection_defense import defended_prompt, validate_output
from .job_analyzer_mock import mock_analyze as _mock_analyze
from .llm_service import LLMService, LLMUnavailableError
from .redactor import PolicyRegistry, RedactionPolicy, Redactor
from ..notify_recipient_policy import for_tenant_or_closed
from ._job_analyzer_repair import gate_problems, mark_repaired, output_problems, repair_prompt
from ._analysis_consensus import CURRENT_SAMPLE, consensus, sample_concurrently, samples_for

logger = logging.getLogger(__name__)

# Sampling for the analysis call. Analysis is STRUCTURED EXTRACTION (a forced tool
# filling a schema), not generation: the same requirement must yield the same
# sources / approvals / report steps on every run. Left unset, the endpoint applies
# its own default (vLLM: the model's generation_config, Gemma ≈ temperature 1.0)
# and the analysis varied run to run. 0 = greedy decoding. Owned here (§4.1: the
# model/tier stays config; the sampling of an extraction feature is not a knob).
ANALYSIS_TEMPERATURE = 0.0

# T-3.4 / F-10: friendly, explicit degradation when the LLM is not configured or
# unreachable. The analyzer surfaces this as a structured error (NOT a silent
# mock and NOT a raw 500 stack) so the route can answer 503 and the FE can render
# a clear "AI chưa được cấu hình" state. Locale-aware human copy; the machine
# `error` code (LLM_UNAVAILABLE) is the stable contract the route maps to 503.
LLM_UNAVAILABLE_MESSAGE_VI = (
    "AI chưa được cấu hình hoặc tạm thời không phản hồi — "
    "chưa thể phân tích yêu cầu lúc này. Vui lòng thử lại sau hoặc "
    "liên hệ quản trị viên để bật trợ lý AI."
)
LLM_UNAVAILABLE_MESSAGE_EN = (
    "The AI assistant is not configured or is temporarily unavailable, so the "
    "requirement could not be analyzed. Please try again later or contact an "
    "administrator to enable the AI assistant."
)


def llm_unavailable_message(locale: str = "vi") -> str:
    """Friendly human-facing copy for the LLM_UNAVAILABLE degradation (T-3.4)."""
    return LLM_UNAVAILABLE_MESSAGE_EN if locale.startswith("en") else LLM_UNAVAILABLE_MESSAGE_VI


class RedactionStrictError(Exception):
    """Raised when strict redaction cannot guarantee a PII-free payload.

    In strict mode (``AGENTOS_REDACTION_STRICT``) the analyzer fails CLOSED:
    rather than silently sending raw or partially-masked text to the LLM, it
    refuses. ``analyze_requirement`` converts this into a structured error
    result (``error="REDACTION_FAILED"``) so the request is rejected, never
    downgraded to an unmasked send.
    """


# ── Tool schema (B5 — submit_analysis) ──────────────────────────────────────

ANALYSIS_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_analysis",
    "description": "Submit structured analysis of business requirement",
    "input_schema": {
        "type": "object",
        "required": [
            "domain_detected", "confidence", "data_sources",
            "business_rules", "decision_points", "human_gates", "summary",
            "detailed_operations",
        ],
        "properties": {
            "domain_detected": {
                "type": "string",
                "enum": ["finance", "hr", "legal", "ecommerce", "ops", "supply_chain", "customer_service", "unknown"],
            },
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "data_sources": {"type": "array", "items": DATA_SOURCE_ITEM_SCHEMA},
            "system_actions": SYSTEM_ACTIONS_PROPERTY,
            "business_rules": {
                "type": "array",
                "items": BUSINESS_RULE_ITEM_SCHEMA,
            },
            "decision_points": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "condition", "branches"],
                    "properties": {
                        "id": {"type": "string"},
                        "condition": {"type": "string"},
                        "branches": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "human_gates": {"type": "array", "items": HUMAN_GATE_ITEM_SCHEMA},
            "notify": NOTIFY_PROPERTY,
            "summary": {"type": "string"},
            "clarification_needed": {
                "type": "array",
                "items": {"type": "string"},
            },
            "detailed_operations": {
                "type": "array",
                "description": (
                    "Ordered data operations the work requires, each as a registry kind + "
                    "explicit params (NOT a vague label). This feeds spec generation."
                ),
                "items": OPERATION_ITEM_SCHEMA,
            },
        },
    },
}

# JSON Schema for output validation (Layer 4). Same as the tool schema, except that an op
# without ``quote`` (or with a non-object ``rule``, which ``repair_shape`` drops) is NOT a
# shape error: it is an op the person did not ask for, which the
# op grounding gate drops (``_op_grounding``) — never a 503 for the whole analysis.
_OUTPUT_SCHEMA: dict[str, Any] = {
    **ANALYSIS_TOOL_SCHEMA["input_schema"],
    "properties": {
        **ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"],
        "detailed_operations": {
            **ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"]["detailed_operations"],
            # ``rule`` is read structurally by the gate (an unknown word asks back), so a
            # slip in its vocabulary is never a reason to refuse the analysis either.
            "items": {**OPERATION_ITEM_SCHEMA, "required": ["kind", "description"],
                      "properties": {**OPERATION_ITEM_SCHEMA["properties"],
                                     "rule": {"type": "object"}}},
        },
    },
}

# ── Mock heuristic lives in job_analyzer_mock.py (split for the <500 LOC guardrail) ──


# ── Redaction policy for analyzer ───────────────────────────────────────────

_ANALYZER_POLICY = RedactionPolicy(
    domain="generic", feature="analyze_requirement", mask_identity=True,
)


def _ensure_policy_registered() -> None:
    """Register the analyzer redaction policy if not already present."""
    reg = PolicyRegistry.get_instance()
    try:
        reg.get("generic", "analyze_requirement")
    except Exception:
        reg.register(_ANALYZER_POLICY)


def apply_redaction(text: str, tenant_id: str, *,
                    force_strict: bool = False) -> tuple[str, dict[str, Any], Any]:
    """G4 — decide how the requirement text is redacted before the LLM.

    PUBLIC boundary: this is the ONE requirement-text redaction-policy entry that
    other lanes (e.g. the ``extract`` operation) reuse so they inherit the exact
    global/tenant strict/mask decision instead of reimplementing a detector. The
    private ``_apply_redaction`` alias below is kept for back-compat with existing
    references.

    Honours the global controls (G7); ``force_strict`` (a run declaring personal data,
    GOV2 / factory R-15) takes the strict branch whatever the flags say:
      - ``redaction_enabled()`` False → skip; reason ``redaction_disabled_globally``.
      - ``redaction_strict()`` True   → fail-closed: apply the analyzer identity
            policy to the text and return the redacted text for the LLM
            (``reason=strict_mode_identity_redaction``, records ``token_map_id``).
      - else (default)                → skip the user-uploaded doc but RECORD the
            reason (``user_uploaded_doc_with_ui_disclaimer``); previously the
            report was a bare ``{"skipped": True}`` with no rationale.

    Returns ``(llm_text, redaction_report, token_map)``. The caller feeds
    ``llm_text`` to the LLM and, in strict mode, restores the model's echoed output
    via ``token_map`` (None when nothing was redacted). Mock keyword detection still
    uses the ORIGINAL text.
    """
    from services.api.config import redaction_enabled, redaction_strict

    # config-sot P3: honour per-tenant redaction overrides (security-sensitive —
    # the override write is audited). A blank tenant → global env/default.
    _rt = tenant_id or None
    if not force_strict and not redaction_enabled(tenant_id=_rt):
        return text, {"tokens_created": 0, "skipped": True,
                      "reason": "redaction_disabled_globally"}, None
    if force_strict or redaction_strict(tenant_id=_rt):
        _ensure_policy_registered()  # the worker path never ran the analyzer's register
        policy = PolicyRegistry.get_instance().get("generic", "analyze_requirement")
        redactor = Redactor()
        redacted, token_map = redactor.redact(text, policy, tenant_id=tenant_id)
        # Fail-closed: strict mode MUST NOT silently send raw PII. If the redactor
        # ever returns a non-string (it does not today for str input, but the
        # contract must hold), refuse rather than fall back to the original text.
        if not isinstance(redacted, str):
            raise RedactionStrictError(
                "strict redaction produced a non-string result; refusing to send raw text"
            )
        # Defense-in-depth: verify no identity leaked through. assert_no_leak raises
        # AssertionError on any masked-identity value still present in the output;
        # in strict mode that is a hard refusal, not a degraded send.
        try:
            redactor.assert_no_leak(redacted, text, policy, tenant_id=tenant_id)
        except AssertionError as exc:
            raise RedactionStrictError(
                f"strict redaction left identity in output: {exc}"
            ) from exc
        return redacted, {"tokens_created": len(token_map.items()), "skipped": False,
                          "reason": "strict_mode_identity_redaction",
                          "token_map_id": token_map.id}, token_map
    return text, {"tokens_created": 0, "skipped": True,
                  "reason": "user_uploaded_doc_with_ui_disclaimer"}, None


#: Back-compat alias (historical "single enforcement site"); prefer :func:`apply_redaction`.
_apply_redaction = apply_redaction


# ── Public API ──────────────────────────────────────────────────────────────

def _resolve_use_mock(mode: str | None, mock: bool | None, tenant_id: str) -> tuple[bool, str]:
    """Decide whether the analyzer runs the deterministic RULE heuristic (mock) or the
    LLM, honouring the explicit analyzer-mode selector (teams-unified-flow R-04 / R-14).

    Precedence (highest first):
      1. ``mock`` — the per-call override (the deterministic-CI signal / a caller forcing
         a path). When given it wins outright, mirroring ``llm_mock_enabled(mock)``.
      2. ``mode`` (or, when None, the tenant/env/Settings ``analyzer_mode``):
           * ``"rule"`` → force the rule heuristic (mock=True), never call the LLM.
           * ``"llm"``  → force the LLM (mock=False); ``LLM_MOCK`` env is IGNORED so an
                          admin who picked LLM is not silently downgraded to the heuristic.
           * ``"auto"`` → the prior behaviour: ``LLM_MOCK`` env (deterministic CI) → LLM,
                          with the A9 low-confidence guided_form fallback still applied.
    Returns ``(use_mock, resolved_mode)`` — the resolved mode is echoed in the result so
    the FE/telemetry can show which analyzer ran (transparency, R-05)."""
    from services.api.config import analyzer_mode as _analyzer_mode, llm_mock_enabled

    resolved_mode = (mode or _analyzer_mode(tenant_id=tenant_id or None) or "auto").strip().lower()
    if mock is not None:
        return bool(mock), resolved_mode
    if resolved_mode == "rule":
        return True, resolved_mode
    if resolved_mode == "llm":
        # Force the LLM path — do NOT let LLM_MOCK silently downgrade an explicit choice.
        return False, resolved_mode
    # "auto" (or any unexpected value): the prior env-driven behaviour.
    return llm_mock_enabled(None), "auto"


def analyze_requirement(
    text: str,
    *,
    tenant_id: str = "",
    session_id: str = "",
    llm: LLMService | None = None,
    mock: bool | None = None,
    mode: str | None = None,
    locale: str = "vi",
    owner_email: str = "",
) -> dict[str, Any]:
    """Analyze a requirement document text and return structured analysis.

    ``mode`` is the explicit analyzer-mode selector (teams-unified-flow R-04 / R-14):
    ``"auto"`` (LLM with rule fallback) | ``"llm"`` (force LLM) | ``"rule"`` (force the
    deterministic heuristic). When None it is resolved from config (tenant_config
    ``analyzer.mode`` → env → Settings, via ``config.analyzer_mode``). ``mock`` is the
    legacy per-call override and still wins when supplied (the CI determinism signal).

    ``owner_email`` = the requesting person's address: its domain belongs to the tenant's
    recipient policy (``notify_recipient_policy``) that filters proposed notify recipients.

    Returns: {ok: bool, data: {analysis: {...}, analyzer_mode: str}, error?: str,
              security_events: list, redaction_report: dict}
    """
    _ensure_policy_registered()

    # Determine analyzer path (rule heuristic vs LLM) from the explicit mode selector.
    use_mock, resolved_mode = _resolve_use_mock(mode, mock, tenant_id)

    security_events: list[str] = []

    # Step 1: PII redaction (G4) — gated by global controls (G7). See
    # _apply_redaction. llm_text is the (possibly redacted) text sent to the LLM;
    # mock keyword detection still uses the ORIGINAL text below. In strict mode a
    # redaction that cannot guarantee a PII-free payload fails CLOSED: we reject
    # the request rather than send unmasked text to the LLM.
    try:
        llm_text, redaction_report, _token_map = apply_redaction(text, tenant_id)
    except RedactionStrictError as exc:
        logger.warning("Strict redaction refused the request: %s", exc)
        return {
            "ok": False,
            "error": "REDACTION_FAILED",
            "security_events": [*security_events, f"redaction_strict_refused: {exc}"],
            "redaction_report": {"tokens_created": 0, "skipped": False,
                                 "reason": "strict_mode_refused"},
        }

    # Step 2: Injection defense (layers 1-3)
    lang_instruction = (
        "\n\nIMPORTANT: Respond ALL text fields (summary, descriptions, conditions, actions) in Vietnamese (tiếng Việt)."
        if locale.startswith("vi") else
        "\n\nIMPORTANT: Respond ALL text fields (summary, descriptions, conditions, actions) in English."
    )
    # Use the redacted text (llm_text) for the prompt sent to the model. In the
    # default/skip path llm_text is the original; under strict mode it is the
    # identity-redacted text, so PII never reaches the LLM.
    final_system, wrapped_user, defense_events = defended_prompt(_SYSTEM_PROMPT + lang_instruction, llm_text, surface="builder")
    security_events.extend(defense_events)

    # Step 3: LLM call (or mock)
    if use_mock:
        analysis = _mock_analyze(text)  # Use original text for keyword detection
    else:
        if llm is None:
            llm = LLMService()

        def _sample() -> tuple[Any, list[str]]:
            """One validated answer: the call + its ONE validation-driven repair."""
            events: list[str] = []
            analysis, shape_fixes = repair_shape(_call_llm(llm, final_system, wrapped_user,
                                                           tenant_id))
            events.extend(f"analysis_shape: {f}" for f in shape_fixes)
            schema_problems = _schema_problems(analysis)
            # The op grounding gate validates the same output: a quoted rule op with an
            # omitted field (no rule / columns / operator / operand) joins the problem list
            # (checked on the person's ORIGINAL words, like the final gate below).
            gate_view = (Redactor().unredact_obj(analysis, _token_map)
                         if _token_map is not None and isinstance(analysis, dict) else analysis)
            problems = schema_problems + gate_problems(gate_view, text)
            if problems:  # ONE validation-driven repair: tell the model what was rejected
                logger.warning("analyze_requirement: repairing invalid output: %s", problems[:5])
                events.append(f"analysis_repair: {len(problems)} violation(s)")
                repaired = _call_llm(llm, final_system, repair_prompt(wrapped_user, problems), tenant_id)
                candidate = repair_shape(repaired)[0] if repaired is not None else None
                # A schema-valid first answer is never traded for a schema-invalid repair
                # (a gate-only repair must not turn held questions into a refused analysis).
                if candidate is not None and (schema_problems or not _schema_problems(candidate)):
                    analysis = mark_repaired(analysis, candidate, gate_view, text, events)
                elif candidate is not None:
                    events.append("analysis_repair: repaired output invalid — kept first")
            if _token_map is not None and isinstance(analysis, dict):
                analysis = Redactor().unredact_obj(analysis, _token_map)
            return analysis, events

        try:
            # k answers, concurrently, through the same gateway; only facts a majority of
            # them state survive (``_analysis_consensus`` — the model is not re-prompted).
            k = samples_for(tenant_id)
            results, errors = sample_concurrently(_sample, k)
            if not results:
                raise errors[0]
            for _answer, events in results:
                security_events.extend(events)
            analysis, stats = consensus([a for a, _ in results], text)
            if k > 1:
                security_events.append(
                    f"analysis_consensus: {stats['valid']}/{k} answer(s) · "
                    f"{stats['dropped']} dropped · {stats['asked']} asked · "
                    f"{stats['replaced'] + stats['added']} taken from the majority")
        except LLMUnavailableError as exc:
            # T-3.4 / F-10: the LLM is missing a key, the circuit breaker is open,
            # or the API is unreachable after retries. Degrade FRIENDLY + EXPLICIT:
            # a stable machine code (LLM_UNAVAILABLE) the route maps to 503, plus
            # locale-aware human copy. We do NOT silently fall back to mock here —
            # the caller must see that AI was unavailable.
            logger.warning("analyze_requirement: LLM unavailable: %s", exc)
            return {
                "ok": False,
                "error": "LLM_UNAVAILABLE",
                "message": llm_unavailable_message(locale),
                "message_vi": LLM_UNAVAILABLE_MESSAGE_VI,
                "security_events": [*security_events, f"llm_unavailable: {exc}"],
                "redaction_report": redaction_report,
            }

    if analysis is None:
        return {
            "ok": False,
            "error": "INVALID_ANALYSIS_OUTPUT",
            "security_events": security_events,
            "redaction_report": redaction_report,
        }

    # Strict mode redacts the requirement before the LLM; the model echoes redacted
    # entities (source names, summary, BR conditions) back as «NAME_n» sentinels.
    # Restore them so a masked sentinel never reaches the spec / the user (the same
    # leak class as the spec-edit «NAME_5»). Mock path has no token_map → no-op.
    if _token_map is not None:
        analysis = Redactor().unredact_obj(analysis, _token_map)

    # Step 4: Output validation (Layer 4)
    analysis, dropped_channels = normalize_analysis_output(analysis)
    # Steps the MODEL adds (a message, an approval, a period) must be grounded in the
    # person's ORIGINAL words — an ungrounded one is dropped and named, never kept. The
    # rule heuristic (mock) is itself a deterministic reading of the text: left as is.
    if not use_mock:
        # Who a notify step may address is the tenant's policy (data), resolved here;
        # unreadable ⇒ closed (no extra recipient proposed; the owner is unaffected).
        policy = for_tenant_or_closed(tenant_id, owner_emails=[owner_email] * bool(owner_email))
        analysis, grounding_events = ground_analysis(analysis, text, recipient_policy=policy)
        security_events.extend(grounding_events)
    if dropped_channels:
        logger.info("Normalized output-only channel from %d input source(s)", dropped_channels)
    valid, violations = validate_output(analysis, _OUTPUT_SCHEMA)
    if not valid:
        logger.warning("Output validation failed: %s", violations)
        security_events.extend(violations)
        return {
            "ok": False,
            "error": "INVALID_ANALYSIS_OUTPUT",
            "security_events": security_events,
            "redaction_report": redaction_report,
        }

    # UX-trust fix: the headline "Độ tin cậy" must reflect the ACTUAL extracted
    # result, not the LLM's free-floating self-report. The model's `confidence`
    # field is its gut-feel — it read 20% for uc10 even though the extraction was
    # faithful, and wrongly tripped the "go manual" recommendation. Derive a GROUNDED
    # confidence from the analysis STRUCTURE the LLM actually produced (concrete data
    # sources + buildable op-chain + process structure) and make THAT the headline +
    # the signal that drives the fallback. The raw self-score is DEMOTED to
    # `llm_self_confidence` (kept for audit/telemetry) and no longer steers the UX.
    # `confidence` becomes the grounded number (the field the FE badge + every
    # downstream consumer read) so a faithful-but-self-doubting analysis (uc10) reads
    # HIGH while a genuinely thin one still reads low. Single demotion contract owner.
    apply_grounded_confidence(analysis)
    grounded = analysis["grounded_confidence"]

    # A9: Low confidence fallback — now gated on the GROUNDED score so manual mode is
    # recommended only when the RESULT is genuinely thin, never on a low LLM gut-feel.
    # ``analyzer_mode`` is echoed (transparency, R-05) so the FE/telemetry can show which
    # analyzer actually ran (auto/llm/rule), including an auto run that fell back to rule.
    result: dict[str, Any] = {"analysis": analysis, "analyzer_mode": resolved_mode}
    if grounded < 0.6:
        result["fallback_offered"] = True
        result["fallback_type"] = "guided_form"
        result["message"] = (
            "I'm not confident about this analysis. "
            "Would you like to review and correct manually?"
        )

    return {
        "ok": True,
        "data": result,
        "security_events": security_events,
        "redaction_report": redaction_report,
    }


def _schema_problems(analysis: Any) -> list[str]:
    return output_problems(analysis, lambda a: validate_output(a, _OUTPUT_SCHEMA),
                           schema=_OUTPUT_SCHEMA)


def _call_llm(
    llm: LLMService, system_prompt: str, user_prompt: str, tenant_id: str
) -> dict[str, Any] | None:
    """Call LLM with tool_use at ANALYSIS_TEMPERATURE; retry once (same prompt) if empty."""
    metadata = {
        "tenant_id": tenant_id or "__default__",
        "dataset_kind": "synthetic",
    }
    if CURRENT_SAMPLE.get() is not None:  # one ``ai_invocations`` row per consensus answer
        metadata["consensus_sample"] = CURRENT_SAMPLE.get()

    resp = llm.complete_with_tool(
        feature="analyze_requirement",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        tools=[ANALYSIS_TOOL_SCHEMA],
        tool_choice={"type": "tool", "name": "submit_analysis"},
        metadata=metadata,
        temperature=ANALYSIS_TEMPERATURE,
    )

    if resp.tool_input:
        return resp.tool_input

    # Retry once (same prompt, same deterministic sampling)
    logger.warning("Empty tool_use response, retrying once")
    resp = llm.complete_with_tool(
        feature="analyze_requirement",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        tools=[ANALYSIS_TOOL_SCHEMA],
        tool_choice={"type": "tool", "name": "submit_analysis"},
        metadata=metadata,
        temperature=ANALYSIS_TEMPERATURE,
    )
    return resp.tool_input
