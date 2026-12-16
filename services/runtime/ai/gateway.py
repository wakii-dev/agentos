"""mini-API-Gateway — the single entry point for an LLM forced-tool call.

Every feature that asks the model to fill a tool (team composition, spec
generation, operation synthesis, spec edit, directive parsing, orchestration)
used to hand-roll the SAME sequence:

    ensure policy → redact(payload, tenant) → injection-defend the prompt
    → complete_with_tool(forced tool_choice) → unredact the model's output
    → (sometimes) gate leftover redaction sentinels

Hand-rolling it 7× drifted: a forgotten ``unredact`` leaked a masked sentinel
(«NAME_5») to the user + into a persisted spec, a missing ``tenant_id`` broke the
redaction TokenMap's tenant scoping, injection patterns were duplicated. This
module owns that cross-cutting sequence ONCE so a call site cannot forget a
security/compliance step. Callers keep what is genuinely theirs — the tool
schema, output validation, and any repair pass.

Boundary (deliberate): this gateway handles the dominant pattern of redacting a
STRUCTURED payload for a forced tool call. The job analyzer's strict-mode TEXT
redaction (globally gated, fail-closed) stays in ``job_analyzer`` — a different
redaction contract, not forced through here.

Designed to be lifted out later: it depends only on ``LLMService`` +
``Redactor`` + ``injection_defense`` (no domain types), so an "AI Platform /
LLM-Gateway" standalone service can wrap this same surface when a second consumer
appears. See docs/specs/mini-api-gateway.html.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from .injection_defense import defended_prompt
from .llm_cost import estimate_cost_usd
from .redactor import PolicyRegistry, RedactionPolicy, Redactor, TokenMap, UnknownPolicyError

logger = logging.getLogger("agentos.ai.gateway")

# The shared "capture / spec" redaction policy (mask identity, keep de-identified
# amounts). Most capture-side features use exactly this; resolving it here removes
# the per-module _ensure_policy + PolicyRegistry.get duplication.
_CAPTURE_POLICY = RedactionPolicy(
    domain="finance", feature="p2_capture_spec_gen",
    mask_identity=True, preserve_deidentified_amounts=True,
)


def capture_spec_policy() -> RedactionPolicy:
    """Return the shared capture/spec redaction policy (register-if-missing)."""
    reg = PolicyRegistry.get_instance()
    try:
        return reg.get("finance", "p2_capture_spec_gen")
    except UnknownPolicyError:
        # First use (or registry reset): register once. Only UnknownPolicyError is
        # recoverable — any other registry fault must propagate (fail-closed).
        reg.register(_CAPTURE_POLICY)
        return _CAPTURE_POLICY


@dataclass
class ToolCallOutcome:
    """Result of a gateway forced-tool call.

    - ``data``: the model's tool_input, ALREADY unredacted (None if the model
      returned nothing).
    - ``token_map`` / ``security_events``: redaction map + injection detections.
    - ``model`` / ``usage`` / ``latency_ms`` / ``cost_usd``: per-call observability
      so a caller/UI can show what a task cost.
    """

    data: dict | None
    token_map: TokenMap | None = None
    security_events: list[str] = field(default_factory=list)
    redactor: Redactor | None = None
    model: str = ""
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    _leftover: list[str] | None = None

    def leftover_tokens(self) -> list[str]:
        """Redaction sentinels the model PARAPHRASED so unredact couldn't restore
        them (e.g. «NAME_5»). A non-empty list means the output is unsafe to
        persist/return — the caller must fail closed. Computed once by the gateway."""
        if self._leftover is not None:
            return self._leftover
        if not self.data or self.redactor is None:
            return []
        return self.redactor.validate_no_leftover_tokens(
            json.dumps(self.data, ensure_ascii=False)
        )


def _observe_redaction(feature: str, tenant_id: str, *, redacted: int, leftover: int) -> None:
    """Emit the REDACTION-specific metrics the gateway alone knows (LLMService owns
    the universal cost/token/latency log+metrics — the single door measures every
    call). Sparse log: only when something was masked or a sentinel leaked through.
    Best-effort: never breaks the call."""
    tid = tenant_id or "__default__"
    try:
        from .metrics import LLM_LEFTOVER_BLOCKED, LLM_REDACTED_TOKENS
        if redacted:
            LLM_REDACTED_TOKENS.labels(feature=feature, tenant_id=tid).inc(redacted)
        if leftover:
            LLM_LEFTOVER_BLOCKED.labels(feature=feature, tenant_id=tid).inc(leftover)
    except Exception:  # noqa: BLE001 — metrics are best-effort
        logger.debug("gateway redaction metrics emit failed", exc_info=True)
    if redacted or leftover:
        logger.info("gateway.redaction feature=%s tenant=%s redacted=%d leftover=%d",
                    feature, tid, redacted, leftover)


def call_tool(
    llm,
    *,
    feature: str,
    system_prompt: str,
    payload: dict,
    tool: dict,
    policy: RedactionPolicy,
    tenant_id: str = "",
    locale: str | None = None,
    metadata: dict | None = None,
    restore: bool = True,
    extra_body: dict | None = None,
    max_tokens: int | None = None,
) -> ToolCallOutcome:
    """Redact → injection-defend → forced-tool call → unredact, in one place.

    ``system_prompt`` is the caller's full system prompt; pass ``locale`` to append
    the standard "Text fields in <lang>" instruction (or bake your own and omit it).
    ``payload`` is the structured input redacted + sent. ``tool`` is the tool schema
    (its ``name`` drives the forced ``tool_choice``). Returns a :class:`ToolCallOutcome`
    whose ``data`` is the model's tool_input UNREDACTED (so a sentinel can never be
    forgotten); the caller does schema validation / repair on it.

    ``extra_body`` is a PER-CALL override of the tier's endpoint fields (spec
    kb-faq-admin-restore OQ-4: ``{"reasoning_effort": "low"}`` for ``kb_derive`` only),
    merged OVER ``LLM_EXTRA_BODY_<TIER>`` for this call alone — the shared tier config is
    never mutated. Gateway-owned keys stay gateway-owned: a reserved key raises
    (rules §4.2, same set as ``config_llm.get_llm_extra_body``). ``max_tokens`` overrides
    the output budget of this call (``None`` keeps ``LLMService``'s default).
    """
    llm = with_extra_body(llm, extra_body)
    if locale is not None:
        lang = ("\n\nText fields in Vietnamese." if locale.startswith("vi")
                else "\n\nText fields in English.")
        system_prompt = system_prompt + lang

    redactor = Redactor()
    redacted, token_map = redactor.redact(payload, policy, tenant_id=tenant_id)
    redacted_count = len(token_map.items())
    final_system, wrapped_user, events = defended_prompt(
        system_prompt, json.dumps(redacted, ensure_ascii=False), surface="builder",
    )
    # Stamp redaction flags so LLMService._audit records that PII WAS masked for this
    # call (compliance: previously redaction happened with no audit trail).
    md: dict[str, Any] = {"tenant_id": tenant_id or "__default__", "dataset_kind": "synthetic"}
    if metadata:
        md.update(metadata)
    # Security flags are authoritative — stamp AFTER the caller merge so caller extras
    # can never silently override the compliance audit fact (PII-masked evidence).
    md["redaction_applied"] = redacted_count > 0
    md["redaction_policy_key"] = f"{policy.domain}/{policy.feature}"
    resp = llm.complete_with_tool(
        feature=feature,
        system_prompt=final_system,
        user_prompt=wrapped_user,
        tools=[tool],
        tool_choice={"type": "tool", "name": tool["name"]},
        metadata=md,
        **({"max_tokens": int(max_tokens)} if max_tokens else {}),
    )
    data = resp.tool_input
    if data is not None and restore:
        data = redactor.unredact_obj(data, token_map)

    # Compute the leftover-sentinel gate ONCE (observability + the caller's
    # fail-closed check share it). Cost/token/latency are measured by LLMService (the
    # single door); the gateway only adds the redaction dimension + surfaces the cost.
    leftover = (
        redactor.validate_no_leftover_tokens(json.dumps(data, ensure_ascii=False))
        if data else []
    )
    _observe_redaction(feature, tenant_id, redacted=redacted_count, leftover=len(leftover))
    # Surface LLMService's authoritative figure; only recompute when it is absent.
    # The recompute MUST pass the provider — a self-hosted call's authoritative cost
    # is 0.0 (ADR-0057), which is falsy, so a provider-blind fallback would re-price
    # it at Sonnet rates (TD-0291) instead of keeping it zero.
    cost_usd = getattr(resp, "cost_usd", 0.0) or estimate_cost_usd(
        resp.model, resp.usage, provider=getattr(resp, "provider", ""))
    return ToolCallOutcome(
        data=data, token_map=token_map, security_events=events, redactor=redactor,
        model=resp.model, usage=dict(resp.usage or {}), latency_ms=resp.latency_ms,
        cost_usd=cost_usd, _leftover=leftover,
    )


class UnknownFeatureError(ValueError):
    """A completion named a ``feature`` absent from the configured feature→tier map.

    The feature drives model routing, cost attribution and the audit row; a free-form
    value (e.g. one typed into a workflow op's params) would silently route to the
    fallback tier and mis-attribute spend, so the gateway refuses it before any call."""


def require_known_feature(feature: str) -> str:
    """Return ``feature`` when it is a key of ``FEATURE_TIER``, else raise
    :class:`UnknownFeatureError`. The map is the single routing SoT
    (:mod:`services.runtime.ai.llm_feature_tier`)."""
    from .llm_feature_tier import FEATURE_TIER

    if feature not in FEATURE_TIER:
        raise UnknownFeatureError(
            f"unknown LLM feature {feature!r}; expected one of {sorted(FEATURE_TIER)}")
    return feature


@dataclass
class TextCallOutcome:
    """Result of a gateway text completion: ``text`` is ALREADY unredacted."""

    text: str
    model: str = ""
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0
    cost_usd: float = 0.0


def complete_text(
    llm,
    *,
    feature: str,
    system_prompt: str,
    user_prompt: str,
    policy: RedactionPolicy,
    tenant_id: str = "",
    model_tier: str = "auto",
    max_tokens: int = 1024,
    metadata: dict | None = None,
) -> TextCallOutcome:
    """Redact → free-text completion → unredact, in one place (TD-1341).

    The text twin of :func:`call_tool` for callers that need prose, not a forced tool.
    Fail-closed at every step: an unknown ``feature`` raises
    :class:`UnknownFeatureError` before anything is sent; a redaction error (e.g. a
    required NER layer unavailable) propagates, so un-masked text never reaches the
    model; a sentinel the model paraphrased so it cannot be restored raises
    :class:`LeftoverSentinelError` instead of returning masked text. Cost/token/latency
    are measured and audited by ``LLMService`` (the single door); the gateway stamps
    the redaction facts into the audit metadata, as :func:`call_tool` does."""
    require_known_feature(feature)
    redactor = Redactor()
    # Both prompts in ONE redact call → one tenant-bound TokenMap, so a name masked in
    # each gets the same sentinel and restores consistently.
    redacted, token_map = redactor.redact(
        {"system": system_prompt or "", "user": user_prompt}, policy, tenant_id=tenant_id)
    red_system, red_user = redacted["system"], redacted["user"]
    redacted_count = len(token_map.items())
    md: dict[str, Any] = dict(metadata or {})
    if tenant_id:
        md.setdefault("tenant_id", tenant_id)
    # Authoritative security flags — stamped AFTER the caller merge (see call_tool).
    md["redaction_applied"] = redacted_count > 0
    md["redaction_policy_key"] = f"{policy.domain}/{policy.feature}"
    resp = llm.complete(
        feature=feature, system_prompt=red_system, user_prompt=red_user,
        model_tier=model_tier, max_tokens=int(max_tokens), metadata=md,
    )
    text = redactor.unredact(resp.text or "", token_map)
    leftover = redactor.validate_no_leftover_tokens(text)
    _observe_redaction(feature, tenant_id, redacted=redacted_count, leftover=len(leftover))
    if leftover:
        raise LeftoverSentinelError(leftover)
    model = getattr(resp, "model", "") or ""
    usage = dict(getattr(resp, "usage", None) or {})
    cost_usd = getattr(resp, "cost_usd", 0.0) or (
        estimate_cost_usd(model, usage, provider=getattr(resp, "provider", ""))
        if model else 0.0)
    return TextCallOutcome(text=text, model=model, usage=usage,
                           latency_ms=getattr(resp, "latency_ms", 0.0) or 0.0,
                           cost_usd=cost_usd)


def with_extra_body(llm: Any, extra_body: dict | None) -> Any:
    """``llm`` whose openai_compat calls send ``extra_body`` over the tier's own fields.

    The override is carried by a per-call subclass instance of the caller's LLMService,
    so the retry/recover path inside ``complete_with_tool`` (TD-0310) keeps it too, and
    nothing global (tier config, env) changes. Anthropic calls ignore it (no such
    endpoint field). Reserved keys raise — ``extra_body`` must never reach the prompt,
    the tool contract or the token budget the gateway owns (rules §4.2)."""
    if not extra_body:
        return llm
    from services.api.config_llm import _EXTRA_BODY_RESERVED

    clash = sorted(_EXTRA_BODY_RESERVED & set(extra_body))
    if clash:
        raise ValueError(f"per-call extra_body may not set gateway-owned field(s): {clash}")
    if not callable(getattr(type(llm), "_invoke_openai_compat", None)):
        # A test double standing in for LLMService has no endpoint to send fields to;
        # every production caller passes LLMService, which always has this method.
        logger.debug("gateway: %s has no openai_compat path — extra_body not applicable",
                     type(llm).__name__)
        return llm
    override = dict(extra_body)

    class _PerCallExtraBody(type(llm)):  # type: ignore[misc, valid-type]
        def _invoke_openai_compat(self, *, tier_cfg: dict, **kw: Any):  # noqa: ANN202
            merged = {**(tier_cfg.get("extra_body") or {}), **override}
            return super()._invoke_openai_compat(tier_cfg={**tier_cfg, "extra_body": merged},
                                                 **kw)

    clone = object.__new__(_PerCallExtraBody)
    clone.__dict__.update(llm.__dict__)
    return clone


# ── Streaming-safe unredact (T-1.1, AC-8.2) ──────────────────────────────────
#
# A redaction sentinel («NAME_1») can be CUT BETWEEN two stream chunks — a naive
# per-chunk unredact would emit the raw halves and leak the mask (or worse, the
# later restore would never fire). stream_unredact() holds back a small tail
# whenever the buffer ends in a *plausible sentinel prefix*, flushes everything
# certainly clean, and fail-closes (same contract as ToolCallOutcome.leftover_tokens)
# if a COMPLETE sentinel survives unredact — i.e. the model emitted a token the
# TokenMap cannot resolve.

# Longest realistic sentinel is «CATEGORY_NNNN» (~16 chars); 32 gives margin per
# AC-8.2 while bounding how long a literal "«" in normal prose can be held back.
_STREAM_TAIL_MAX = 32
# A *prefix* of the sentinel grammar «[A-Z]+_[0-9]+» — anchored to the buffer end.
_SENTINEL_PREFIX_RE = re.compile(r"«[A-Z]*(?:_\d*)?$")


class LeftoverSentinelError(RuntimeError):
    """A complete redaction sentinel survived unredact in a streamed reply.

    Mirrors the ``leftover_tokens`` fail-closed gate of :func:`call_tool`: the
    output is unsafe to return/persist, so the stream must terminate with an
    error instead of leaking masked sentinels to the user.
    """

    def __init__(self, leftover: list[str]):
        super().__init__(f"unresolved redaction sentinels in stream: {leftover}")
        self.leftover = leftover


def _pending_sentinel_start(buf: str) -> int:
    """Index where a possibly-incomplete sentinel begins, or ``len(buf)``.

    Everything before the returned index is safe to unredact + flush. A tail is
    held back only when it (a) starts at the LAST ``«``, (b) has no closing
    ``»`` yet, (c) still matches the sentinel-prefix grammar, and (d) is within
    the ``_STREAM_TAIL_MAX`` window — otherwise it is ordinary prose (e.g. a
    French quote) and flows through.
    """
    idx = buf.rfind("«")
    if idx == -1:
        return len(buf)
    tail = buf[idx:]
    if "»" in tail:
        return len(buf)  # last sentinel already complete — nothing pending
    if len(tail) <= _STREAM_TAIL_MAX and _SENTINEL_PREFIX_RE.match(tail):
        return idx
    return len(buf)


def stream_unredact(chunks: Iterable[str], token_map: TokenMap) -> Iterator[str]:
    """Unredact a stream of text chunks with a tail-buffer (AC-8.2).

    Yields cleaned text as soon as it is CERTAIN no sentinel straddles the chunk
    boundary; at end-of-stream the residual buffer is flushed. Fail-closed: if a
    complete sentinel cannot be resolved by ``token_map`` (model paraphrase /
    cross-tenant map), :class:`LeftoverSentinelError` is raised before that text
    is emitted. Does NOT change :func:`call_tool` — this is the streaming twin
    of its unredact + leftover gate.
    """
    redactor = Redactor()

    def _clean(part: str) -> str:
        restored = redactor.unredact(part, token_map)
        leftover = redactor.validate_no_leftover_tokens(restored)
        if leftover:
            raise LeftoverSentinelError(leftover)
        return restored

    buf = ""
    for chunk in chunks:
        if not chunk:
            continue
        buf += chunk
        flush_to = _pending_sentinel_start(buf)
        if flush_to > 0:
            out = _clean(buf[:flush_to])
            buf = buf[flush_to:]
            if out:
                yield out
    if buf:
        out = _clean(buf)
        if out:
            yield out


__all__ = [
    "call_tool",
    "complete_text",
    "require_known_feature",
    "TextCallOutcome",
    "UnknownFeatureError",
    "capture_spec_policy",
    "stream_unredact",
    "with_extra_body",
    "LeftoverSentinelError",
    "ToolCallOutcome",
]
