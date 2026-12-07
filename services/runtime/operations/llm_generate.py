"""``llm_generate`` operation — the pure-LLM boundary (spec R-07, W4 T-4.1).

This is the foundation brick for every *pure-LLM* worker (An Tóm Lược / summarize,
An Trích Xuất / extract, An Phân Loại / classify and the waves after them): a
parameterized step that sends a prompt through the **existing** LLM gateway
(:func:`services.runtime.ai.gateway.complete_text` over
:class:`services.runtime.ai.llm_service.LLMService`, which redacts PII before the
model and restores it after) and returns the generated text. It is NOT a new client — it reuses the one centralised door so cost,
redaction, breaker, retry and audit all stay in one place.

Three properties make it safe to run inside the deterministic worker interpreter:

* ``${ref}`` substitution — the ``prompt`` / ``system_prompt`` templates are
  resolved against the run blackboard (declared inputs + every upstream op's
  output) BEFORE the call, so a pure-LLM step composes on the same wiring as the
  deterministic ops.
* fail-closed MOCK in a trial — during a pre-activation trial (``ctx.extra
  ["trial"]``), with the global ``LLM_MOCK`` flag, or when no API key is
  configured, the op returns a deterministic mock string and **never** calls the
  real LLM on sample data (cost + non-determinism). This mirrors ``fetch``'s
  fail-closed contract (it raises ``FetchNotAvailable``; this op degrades to a
  labelled mock so a summarize/classify step still produces a sample output).
* cost-budget guard — before any real call the op estimates the call's USD cost
  from its model tier + token budget (reusing :func:`estimate_cost_usd`) and
  raises :class:`CostBudgetExceeded` when it exceeds the per-op or global ceiling
  (``settings.llm_op_cost_budget_usd``). A pure-LLM step can never silently run
  away on spend.

The gateway call is synchronous (``gateway.complete_text`` → ``LLMService.complete``); the interpreter runs
inside an event loop, so the blocking call is dispatched with
``asyncio.to_thread`` to avoid stalling the loop.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import pandas as pd

from . import _llm_grounding
from .base import OpContext, OperationError, register

logger = logging.getLogger(__name__)

# A single ``${ ... }`` placeholder. The body is a dotted lookup path, optionally
# suffixed with ``?`` to mark it OPTIONAL (missing → empty string instead of an
# error). Matches the blackboard-ref form used by the run engines (workflow.py).
_REF_RE = re.compile(r"\$\{([^}]+)\}")


class CostBudgetExceeded(OperationError):
    """The estimated cost of this ``llm_generate`` call exceeds the budget ceiling."""


def _lookup(path: str, blackboard: dict[str, Any]) -> Any:
    """Resolve a dotted ``a.b.c`` path against the blackboard.

    Direct keys win first (the interpreter seeds both ``op_id`` and
    ``op_id.output`` as flat keys), then a dotted walk into dict/attr values.
    Returns ``None`` when any segment is missing (the caller decides required vs
    optional)."""
    if path in blackboard:
        return blackboard[path]
    cur: Any = blackboard
    for seg in path.split("."):
        if seg.startswith("_"):
            # Never walk private/dunder attributes (`${input.__class__}` …) —
            # the attr fallback below is for column access only.
            return None
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        elif isinstance(cur, pd.DataFrame) and seg in cur.columns:
            cur = cur[seg]
        elif hasattr(cur, seg):
            cur = getattr(cur, seg)
        else:
            return None
    return cur


def _stringify(value: Any) -> str:
    """Render a blackboard value into prompt text deterministically.

    A DataFrame becomes its CSV (stable row/col order — no index); a Series (a
    single referenced column, e.g. ``${input.text}``) becomes its values one per
    line (no index/dtype noise); other values use ``str``. ``None`` renders empty
    (only reached for an OPTIONAL ref)."""
    if value is None:
        return ""
    if isinstance(value, pd.DataFrame):
        return value.to_csv(index=False)
    if isinstance(value, pd.Series):
        return "\n".join("" if v is None else str(v) for v in value.tolist())
    return str(value)


def _substitute(template: str, blackboard: dict[str, Any], *, op_id: str | None,
                wrap: bool = False) -> str:
    """Substitute every ``${ref}`` in ``template`` from the blackboard.

    A bare ``${ref}`` is REQUIRED: an unresolved one fails closed (the prompt
    would otherwise silently lose context). ``${ref?}`` is OPTIONAL (missing →
    ``""``). This keeps a pure-LLM step honest about its inputs. ``wrap`` (a step
    fed by external data, R-8): EACH substituted value goes into the labelled
    ``untrusted_block``; the author's text around it stays outside (NF-3)."""
    from services.runtime.tools.mcp_provenance import untrusted_block

    def repl(match: "re.Match[str]") -> str:
        body = match.group(1).strip()
        optional = body.endswith("?")
        path = body[:-1].strip() if optional else body
        value = _lookup(path, blackboard)
        if value is None and not optional:
            raise OperationError(
                f"prompt references ${{{path}}} which resolved to nothing; "
                f"make it optional (${{{path}?}}) or wire the upstream output",
                op_id=op_id,
                kind="llm_generate",
            )
        text = _stringify(value)
        return untrusted_block(text) if wrap and value is not None else text

    return _REF_RE.sub(repl, template)


def untrusted_flag(ctx: OpContext) -> tuple[str, ...]:
    """The step's external sources set by the step executor (``run_skill_spec_exec``,
    R-8); ``()`` ⇒ no flag, the prompt is built as before."""
    raw = ctx.extra.get("_untrusted_sources")
    return tuple(str(s) for s in raw) if isinstance(raw, (list, tuple)) else ()


def _lineage_proven(sources: tuple[str, ...]) -> bool:
    """A named source, not only ``unknown`` (definition missing / lookup failed)."""
    from services.runtime.tools.mcp_external_call import UNKNOWN_SOURCE

    return any(s != UNKNOWN_SOURCE for s in sources)


# Approximate output-token reservation for the cost estimate when the prompt is
# token-light: budget for the full ``max_tokens`` of output (the worst case) and
# a rough input-token count (~4 chars/token). Deterministic — no provider call.
_CHARS_PER_TOKEN = 4


def _estimate_pre_call_cost(
    *, prompt: str, system_prompt: str, feature: str, model_tier: str,
    max_tokens: int, tenant_id: str | None
) -> tuple[float, str]:
    """Estimate a call's USD cost BEFORE invoking the gateway.

    Resolves the concrete provider+model the gateway would pick — SAME ``feature`` +
    ``model_tier`` + tenant override the real call resolves with, so the price
    tier always matches the actual call (a hardcoded feature here would price a
    standard/heavy-tier call at the light rate and let it slip past the budget) —
    and assumes worst-case output (full ``max_tokens``). Passing the PROVIDER keeps
    the estimate consistent with the authoritative post-call cost: a self-hosted
    (``openai_compat``) call is priced at 0.0 (ADR-0057), so a USD budget never
    blocks a call that will be recorded as free. Returns ``(cost_usd, model)``."""
    from services.runtime.ai.llm_cost import estimate_cost_usd
    from services.runtime.ai.llm_service import _resolve_tier_config

    _tier, tier_cfg = _resolve_tier_config(feature, model_tier, tenant_id)
    model = tier_cfg["model"]
    input_tokens = (len(prompt) + len(system_prompt)) // _CHARS_PER_TOKEN + 1
    usage = {"input_tokens": input_tokens, "output_tokens": max_tokens}
    return estimate_cost_usd(model, usage, provider=tier_cfg.get("provider", "")), model


def _budget_ceiling(params: dict) -> float:
    """The effective USD ceiling: the tighter of the per-op ``cost_budget_usd``
    and the global ``settings.llm_op_cost_budget_usd`` (0/absent on a side = that
    side imposes no cap). Returns 0.0 when neither caps (guard disabled)."""
    from services.api.config import llm_op_cost_budget_usd

    global_cap = llm_op_cost_budget_usd()
    op_cap_raw = params.get("cost_budget_usd")
    op_cap = float(op_cap_raw) if op_cap_raw is not None else 0.0
    caps = [c for c in (global_cap, op_cap) if c and c > 0]
    return min(caps) if caps else 0.0


def _mock_text(prompt: str, *, reason: str) -> str:
    """A deterministic, clearly-labelled mock generation for trial/mock mode.

    Stable for a given prompt (no wall-clock, no randomness) so a trial is
    reproducible and never green-washes a real generation."""
    head = prompt.strip().splitlines()[0] if prompt.strip() else ""
    snippet = head[:80]
    return f"[MÔ PHỎNG · {reason}] {snippet}".rstrip()


def _llm_unavailable_reason(feature: str, model_tier: str, tenant_id: str | None) -> str | None:
    """``None`` when the LLM the gateway WOULD call for this ``feature``/``model_tier`` is
    reachable from config, else a reason. The platform self-hosts (ADR-0057): an
    ``openai_compat`` tier with a ``base_url`` needs NO key (ollama/vLLM), so checking the
    Anthropic key alone wrongly flags a live self-hosted deploy as "no-api-key" (F-5/ND-1).
    Resolve the SAME tier config the real call uses and judge the provider on its own terms."""
    from services.runtime.ai.llm_service import _resolve_tier_config

    try:
        _tier, cfg = _resolve_tier_config(feature, model_tier, tenant_id)
    except Exception:  # noqa: BLE001 - config read error → treat as unavailable, fail-closed
        return "no-llm-config"
    provider = (cfg.get("provider") or "").strip().lower()
    if provider == "anthropic":
        from services.api.config import settings
        return None if (settings.anthropic_api_key or "").strip() else "no-api-key"
    # openai_compat (ollama/vLLM): a base_url is enough; the api_key is optional.
    return None if (cfg.get("base_url") or "").strip() else "no-llm-endpoint"


def _is_trial_or_mock(ctx: OpContext, *, feature: str = "narrative",
                      model_tier: str = "auto", tenant_id: str | None = None) -> str | None:
    """Return a mock-reason string when the op MUST NOT call the real LLM, else
    ``None``. Fail-closed precedence: an explicit trial flag, the global mock
    switch, then an unreachable LLM for THIS call (resolved from the feature's tier
    config — self-hosted openai_compat counts as reachable, not just an Anthropic key)."""
    from services.api.config import llm_mock_enabled

    if ctx.extra.get("trial"):
        return "trial"
    if llm_mock_enabled():
        return "mock"
    return _llm_unavailable_reason(feature, model_tier, tenant_id)


@register("llm_generate")
async def execute(params: dict, data, ctx: OpContext):
    op_id = ctx.extra.get("_current_op_id")
    prompt_tmpl = params.get("prompt") or ""
    if not prompt_tmpl:
        raise OperationError("llm_generate requires a non-empty 'prompt'", op_id=op_id, kind="llm_generate")

    blackboard: dict[str, Any] = ctx.extra.get("_blackboard") or {}
    # When the op has a resolved input_ref, expose it under `input` too so a prompt
    # can reference ${input} without knowing the upstream op id.
    if data is not None:
        blackboard = {**blackboard, "input": data}

    sources = untrusted_flag(ctx)
    system_tmpl = params.get("system_prompt") or ""
    if sources and _lineage_proven(sources) and _REF_RE.search(system_tmpl):
        # R-8 / OQ-13: the system prompt is the author's instruction channel; a value
        # of a step fed by external data must not land there (fail-loud).
        raise OperationError(
            "system_prompt của llm_generate không được chứa ${…} ở bước nhận dữ liệu từ "
            f"nguồn ngoài ({', '.join(sources)}); chuyển tham chiếu sang prompt.",
            op_id=op_id, kind="llm_generate")
    prompt = _substitute(prompt_tmpl, blackboard, op_id=op_id, wrap=bool(sources))
    system_prompt = _substitute(system_tmpl, blackboard, op_id=op_id, wrap=bool(sources))
    # Not sent to the model (the text returned when grounding fails): never wrapped.
    fallback = _substitute(params.get("ungrounded_fallback") or "", blackboard, op_id=op_id)
    feature = params.get("feature") or "narrative"
    # The feature is user-authored; refuse one the routing map does not know (TD-1341)
    # BEFORE the mock short-circuit so a trial already surfaces the misconfiguration.
    from services.runtime.ai.gateway import UnknownFeatureError, require_known_feature
    try:
        require_known_feature(feature)
    except UnknownFeatureError as exc:
        raise OperationError(str(exc), op_id=op_id, kind="llm_generate") from exc
    model_tier = params.get("model_tier") or "auto"
    max_tokens = int(params.get("max_tokens") or 1024)
    output_field = params.get("output_field")
    tenant_id = ctx.extra.get("tenant_id") or ctx.extra.get("tenant_of")

    # Fail-closed: in a trial / mock / unreachable-LLM context, never touch the real LLM.
    mock_reason = _is_trial_or_mock(ctx, feature=feature, model_tier=model_tier,
                                    tenant_id=tenant_id)
    if mock_reason is not None:
        # A TRIAL (pre-activation dry-run) legitimately mocks: record the simulation so
        # the trial runner surfaces status "simulated" (same contract as fetch →
        # FetchNotAvailable, AC-7.1) instead of green/red-washing acceptance on mock text.
        if ctx.extra.get("trial"):
            ctx.extra.setdefault("_llm_simulated", []).append(op_id or "llm_generate")
            text = _mock_text(prompt, reason=mock_reason)
            return _shape_output(text, data, output_field)
        # A REAL run must NOT emit a labelled placeholder downstream — it would be
        # written to a system of record (e.g. a Jira comment to the requester, F-5).
        # The LLM is unavailable (global mock flag on, or no key/endpoint configured):
        # fail-loud so the step degrades with a reason, never a fabricated answer (§0,
        # §4.6 withhold-until-verified).
        raise OperationError(
            f"llm_generate không gọi được LLM ({mock_reason}) trong một lượt chạy thật — "
            "dừng bước thay vì ghi nội dung mô phỏng ra hệ thống. Kiểm cấu hình LLM tier "
            f"(feature={feature}).",
            op_id=op_id, kind="llm_generate")

    # Cost-budget guard — estimate BEFORE the call and fail closed if over budget.
    ceiling = _budget_ceiling(params)
    if ceiling > 0:
        est_cost, _model = _estimate_pre_call_cost(
            prompt=prompt, system_prompt=system_prompt, feature=feature,
            model_tier=model_tier, max_tokens=max_tokens, tenant_id=tenant_id,
        )
        if est_cost > ceiling:
            raise CostBudgetExceeded(
                f"estimated cost ${est_cost:.6f} exceeds budget ${ceiling:.6f} "
                f"(tier={model_tier}, max_tokens={max_tokens}); raise the budget "
                f"or lower max_tokens / model_tier",
                op_id=op_id, kind="llm_generate",
            )

    # The gateway is synchronous; the interpreter is async → run off the loop.
    # It redacts PII before the model and restores it after; a redaction error raises
    # (fail-closed) and is surfaced below as this op's failure (TD-1341).
    def _call():
        from services.runtime.ai.gateway import capture_spec_policy, complete_text
        from services.runtime.ai.llm_service import LLMService
        return complete_text(
            LLMService(),
            feature=feature,
            system_prompt=system_prompt,
            user_prompt=prompt,
            policy=capture_spec_policy(),
            tenant_id=tenant_id or "",
            model_tier=model_tier,
            max_tokens=max_tokens,
        )

    try:
        resp = await asyncio.to_thread(_call)
    except OperationError:
        raise
    except Exception as exc:  # gateway error (unavailable, breaker) — fail closed
        raise OperationError(
            f"llm_generate call failed: {exc}", op_id=op_id, kind="llm_generate"
        ) from exc

    text = resp.text or ""
    if params.get("ground_identifiers"):
        text = _ground(text, prompt_tmpl, blackboard, fallback, feature, op_id, ctx)
    return _shape_output(text, data, output_field)


def _ground(text: str, prompt_tmpl: str, blackboard: dict[str, Any], fallback: str,
            feature: str, op_id: str | None, ctx: OpContext) -> str:
    """Identifier grounding (#2570): ``text`` unless it carries a number/code the model was
    not given — then ``fallback``. The source is read from the blackboard (before redaction);
    ``text`` is already restored by the gateway. Only counts and kinds leave this function."""
    leaves = _llm_grounding.prompt_leaves(prompt_tmpl, lambda path: _lookup(path, blackboard))
    found = _llm_grounding.find_ungrounded(text, leaves)
    if not found:
        return text
    from services.runtime.ai.metrics import LLM_UNGROUNDED

    kinds = sorted({f.kind for f in found})
    lengths = sorted(len(f.value) for f in found)
    for kind in kinds:
        LLM_UNGROUNDED.labels(feature=feature, kind=kind).inc()
    logger.warning("llm_generate.ungrounded run_id=%s op_id=%s kind=%s lengths=%s",
                   ctx.extra.get("run_id"), op_id, ",".join(kinds), lengths)
    names = {"digits": "số", "code": "mã"}
    ctx.extra.setdefault("warnings", []).append(
        "Đã thay phần văn bản do mô hình viết bằng câu dự phòng vì có "
        f"{len(found)} số hoặc mã không có trong dữ liệu đầu vào "
        f"({', '.join(names[k] for k in kinds)}; độ dài: {', '.join(map(str, lengths))} ký tự)")
    return fallback


def _shape_output(text: str, data, output_field):
    """Return the generated text, or — when a table input + ``output_field`` was
    given — a COPY of that frame with the text written into ``output_field`` (so a
    downstream op can keep operating on a frame). Never mutates the input."""
    if output_field and isinstance(data, pd.DataFrame):
        out = data.copy()
        out[output_field] = text
        return out
    return text


__all__ = ["execute", "CostBudgetExceeded", "untrusted_flag"]
