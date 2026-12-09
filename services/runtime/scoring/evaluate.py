"""Generic, config-driven LLM-as-judge for Conversation/Document QA scoring.

``evaluate_rubric`` turns a :class:`RubricConfig` (the DATA rule surface) into an
LLM judgement: the prompt AND the expected JSON schema are BUILT ENTIRELY FROM the
rubric (steps / max / criteria / penalties / intents). There is ZERO use-case-
specific text in this module — the pharmacist rubric is just one ``RubricConfig``
fixture (``pharma_chat_v1``); a call-centre / contract-review rubric flows through
the identical code.

Division of labour (design — plan §Score model):
    * The LLM JUDGES ONLY: per-step scores + evidence, a communication-deduction
      magnitude, and a critical (điểm-liệt) percentage + reason. It NEVER computes
      totals (a POC proved the LLM mis-computes them).
    * :func:`aggregate` does ALL the arithmetic, deterministically.

``score_conversation`` is the thin end-to-end helper: evaluate → aggregate →
:class:`ScoreResult`.

The model/provider is chosen purely by config via the ``tier`` (light/standard/
heavy) — locally standard→ollama qwen; a deploy points it at vLLM/Anthropic with
no code change (see services/api/config_infra.get_llm_tier_config).
"""
from __future__ import annotations

from typing import Any

from .aggregate import ScoreResult, aggregate
from .conversation import ConversationFacts, analyze, should_autopass
from .rubric import APPLIES_ALL, RubricConfig


class EvaluateParseError(ValueError):
    """The LLM response could not be parsed into the expected judgement JSON."""


# ── Prompt construction (100% derived from the RubricConfig) ─────────────────


def _build_system_prompt(rubric: RubricConfig) -> str:
    """A generic, rubric-agnostic judge instruction. No use-case text."""
    return (
        "You are a strict, objective quality-assurance evaluator. You are given a "
        "scoring RUBRIC and a piece of TEXT (a conversation transcript or document). "
        "Judge the TEXT against EACH rubric step INDEPENDENTLY, using only that "
        "step's stated criteria and the evidence actually present in the TEXT.\n"
        "Rules you MUST follow:\n"
        "1. Score each step within its allowed range [0, max]. Award partial credit.\n"
        "2. Do NOT compute totals, sums, averages, or an overall score — output ONLY "
        "per-step scores and the requested flags. Arithmetic is done downstream.\n"
        "3. Give a SHORT evidence note (one sentence) per step, quoting/paraphrasing "
        "the decisive part of the TEXT. Write evidence in the rubric's locale "
        f"('{rubric.locale}').\n"
        "4. Be conservative: if the criterion is not met or there is no evidence, "
        "score low and say so.\n"
        + (
            "\nDEDUCTION MODE (this rubric): do NOT award points from zero. Each step "
            "STARTS AT FULL marks. For each step report a DEDUCTION (points to SUBTRACT) "
            "ONLY for a violation you actually observe in the TEXT per the step's criteria; "
            "use deduction=0 when the step is fine OR when the conversation did NOT reach "
            "that step / the step does not apply (AUTO-PASS). Never deduct for a step the "
            "chat never got to.\n"
            "PHẦN LỚN hội thoại NGẮN và kết thúc sớm (KH hỏi rồi ngừng) — điều đó BÌNH THƯỜNG, "
            "KHÔNG phải lỗi. Chỉ đánh true cho một vi phạm khi có BẰNG CHỨNG CỤ THỂ trong TEXT đúng "
            "theo precondition của vi phạm đó. Khi nghi ngờ / bước chưa tới → false.\n"
            if getattr(rubric, "mode", "additive") == "deduction" else ""
        )
        + "5. Reply with a SINGLE valid JSON object and nothing else (no markdown, no "
        "commentary)."
    )


def _build_user_prompt(text: str, rubric: RubricConfig, intent: str | None,
                       facts: ConversationFacts | None = None) -> str:
    """Render the rubric + text into the judge prompt and describe the exact JSON
    shape expected back — every part derived from the rubric config."""
    lines: list[str] = []
    lines.append("# RUBRIC")
    lines.append(f"rubric_id: {rubric.id}   locale: {rubric.locale}")

    # Intent classification (only when the rubric declares intents).
    if rubric.intents and intent is None:
        lines.append("")
        lines.append("## INTENT")
        lines.append(
            "First classify the conversation intent as EXACTLY ONE of: "
            + ", ".join(rubric.intents)
            + ". Put it in the JSON field \"intent\"."
        )
    elif intent is not None:
        lines.append("")
        lines.append(f"## INTENT (given, do not reclassify): {intent}")

    # Steps — id, label, max, criteria, applicability.
    lines.append("")
    _ded = getattr(rubric, "mode", "additive") == "deduction"
    lines.append("## STEPS — for EACH violation id listed, decide true (đúng là có xảy ra trong TEXT) or false. Quyết định TỪNG cái một cách cụ thể; false nếu bước chưa tới/không áp dụng. KHÔNG mặc định false cho tất cả — soi kỹ." if _ded else "## STEPS (score each in [0, max])")
    for s in rubric.steps:
        applies = "all intents" if APPLIES_ALL in s.applies_to else ", ".join(s.applies_to)
        lines.append(
            f"- id={s.id} | label={s.label} | max={s.max} | applies_to=[{applies}]\n"
            f"    criteria: {s.criteria}"
            + ("".join(f"\n    VI PHẠM (id={v['id']}, -{v['deduct']}đ): {v['desc']}" for v in getattr(s, "violations", []))
               if _ded and getattr(s, "violations", None) else "")
        )

    # Penalties — deduction magnitude + critical levels.
    ded_max = 0.0
    crit_levels: list[dict[str, Any]] = []
    for p in rubric.penalties:
        if p.type == "deduction":
            ded_max = max(ded_max, float(p.max_deduct))
        elif p.type == "critical":
            crit_levels.extend(p.levels)
    lines.append("")
    lines.append("## PENALTIES")
    lines.append(
        f"- communication_deduction: a NON-NEGATIVE magnitude in [0, {ded_max}] to "
        "subtract for presentation/communication problems (0 if none)."
    )
    if crit_levels:
        opts = "; ".join(
            f"{lv.get('pct')}% when: {lv.get('when', '')}" for lv in crit_levels
        )
        allowed = sorted({0} | {int(lv.get("pct", 0)) for lv in crit_levels})
        lines.append(
            "- critical_pct: a critical (fatal) penalty PERCENTAGE. Use 0 if none, "
            f"otherwise EXACTLY ONE of {allowed}. Levels: {opts}. "
            "Also give critical_reason (short, or empty string)."
        )
    else:
        lines.append("- critical_pct: always 0 (this rubric defines no critical rule).")

    # Exact expected JSON schema (derived: the step ids the judge must fill).
    if getattr(rubric, "mode", "additive") == "deduction":
        step_schema = ", ".join(
            ((f'"{s.id}": {{' + ", ".join(f'"{v["id"]}": <true|false>' for v in s.violations) + ', "reason": "<trích câu vi phạm>"}}')
             if getattr(s, "violations", None)
             else f'"{s.id}": {{"deduction": <number 0..{s.max}>, "reason": "<text>"}}')
            for s in rubric.steps
        )
    else:
        step_schema = ", ".join(
            f'"{s.id}": {{"score": <number>, "evidence": "<text>"}}' for s in rubric.steps
        )
    intent_field = (
        '"intent": "<one of the intents above>", ' if (rubric.intents and intent is None) else ""
    )
    lines.append("")
    lines.append("## OUTPUT — return EXACTLY this JSON shape")
    lines.append(
        "{ "
        + intent_field
        + '"per_step": {' + step_schema + "}, "
        + '"communication_deduction": <number>, '
        + '"critical_pct": <number>, "critical_reason": "<text>" }'
    )

    if facts is not None and getattr(rubric, "mode", "additive") == "deduction":
        lines.append("")
        lines.append("## CẤU TRÚC HỘI THOẠI (facts xác định sẵn — TIN các fact này)")
        lines.append(
            f"- Người nhắn CUỐI: {facts.last_speaker}. "
            + ("KH đã NGỪNG trả lời / hội thoại tự đóng." if facts.customer_no_reply_at_end
               else "KH vẫn còn tương tác đến cuối.")
        )
        lines.append(
            f"- Hội thoại {'ĐÃ' if facts.reached_checkout else 'CHƯA rõ ràng'} tới bước chốt đơn."
        )
        lines.append(
            "- QUY TẮC: nếu KH đã tự cung cấp thông tin (địa chỉ/SĐT/PT giao/PT thanh toán) HOẶC "
            "hội thoại chưa tới bước đó (KH không phản hồi) → các bước xác nhận địa chỉ/giao/"
            "thanh toán/tổng hợp đơn AUTO-PASS, KHÔNG trừ điểm (không bắt worker hỏi lại)."
        )

    lines.append("")
    lines.append("# TEXT")
    lines.append(text or "")
    return "\n".join(lines)


# ── Tolerant JSON parsing of the LLM judgement ───────────────────────────────


def _parse_judgement(raw_text: str) -> dict[str, Any]:
    """Parse the LLM response into a dict, tolerating markdown fences and any prose
    surrounding the JSON object. Reuses the shared gateway extractor (DRY,
    TD-0310) so QA scoring and the forced-tool fallback share ONE tolerant parser;
    raises :class:`EvaluateParseError` when no JSON object can be recovered."""
    if not raw_text or not raw_text.strip():
        raise EvaluateParseError("empty LLM response")
    from services.runtime.ai.llm_structured_fallback import extract_json_object

    obj = extract_json_object(raw_text)
    if obj is not None:
        return obj
    raise EvaluateParseError(f"could not parse JSON judgement from: {raw_text[:200]!r}")


def _coerce_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _normalise(data: dict[str, Any], rubric: RubricConfig, intent: str | None) -> dict[str, Any]:
    """Shape the raw LLM dict into the stable judgement contract that feeds
    :func:`aggregate` — keeping only known step ids, coercing numbers."""
    raw_steps = data.get("per_step") or {}
    per_step: dict[str, dict[str, Any]] = {}
    _ded = getattr(rubric, "mode", "additive") == "deduction"
    def _truthy(x):
        return x is True or str(x).strip().lower() in ("true", "1", "yes", "co", "có", "x")
    for s in rubric.steps:
        got = raw_steps.get(s.id) or {}
        if _ded and getattr(s, "violations", None):
            rawv = got.get("violations")
            if isinstance(rawv, list):
                trig = [str(x) for x in rawv]
            else:  # per-violation yes/no map
                trig = [v["id"] for v in s.violations if _truthy(got.get(v["id"]))]
            per_step[s.id] = {"violations": trig, "reason": str(got.get("reason", got.get("evidence", "")) or "")}
        elif _ded:
            per_step[s.id] = {"deduction": _coerce_float(got.get("deduction"), 0.0),
                              "reason": str(got.get("reason", "") or "")}
        else:
            per_step[s.id] = {"score": _coerce_float(got.get("score"), 0.0),
                              "evidence": str(got.get("evidence", "") or "")}
    # Explicit intent arg wins (no reclassification); else the LLM's classification.
    final_intent = intent if intent is not None else str(data.get("intent", "") or "")
    return {
        "intent": final_intent,
        "per_step": per_step,
        "communication_deduction": _coerce_float(data.get("communication_deduction"), 0.0),
        "critical_pct": _coerce_float(data.get("critical_pct"), 0.0),
        "critical_reason": str(data.get("critical_reason", "") or ""),
    }


# ── Public API ───────────────────────────────────────────────────────────────


def evaluate_rubric(
    text: str,
    rubric: RubricConfig,
    *,
    tier: str = "standard",
    vision_tier: str = "vision",
    intent: str | None = None,
    service: Any = None,
    metadata: dict | None = None,
    max_tokens: int = 2048,
    use_vision: bool | None = None,
) -> dict[str, Any]:
    """Judge ``text`` against ``rubric`` with an LLM and return the per-step scores.

    Returns ``{intent, per_step:{...}, communication_deduction, critical_pct,
    critical_reason}`` — the exact input shape :func:`aggregate` wants. The prompt+
    schema are built from the rubric (generic). The LLM judges ONLY; it does no
    arithmetic. ``service`` may be an injected LLMService (tests); otherwise the
    shared gateway is used, dispatching to the provider configured for ``tier``.

    Vision routing (Stage-4, config-driven): when the conversation carries image
    urls AND vision is enabled, the call is routed to ``vision_tier`` WITH the images
    attached; otherwise the plain ``tier`` text path (UNCHANGED). ``use_vision``:
    ``None`` = auto (config gate + images present); ``True`` = iff images present;
    ``False`` = never (text-only).

    Deduction rubrics additionally get deterministic AUTO-PASS gating
    (:func:`_apply_autopass_gating`) from conversation-structure facts.
    """
    rubric.validate()
    from services.runtime.ai.llm_service import LLMService

    from .images import extract_image_urls

    facts = analyze(text)

    # Vision routing: attach images + route to vision_tier when present + enabled.
    images: list[str] = []
    if use_vision is not False:
        gate_on = True
        if use_vision is None:
            from services.api.config import get_scoring_vision_enabled
            gate_on = get_scoring_vision_enabled()
        if gate_on:
            images = extract_image_urls(text)
    call_tier = vision_tier if images else tier
    call_images = images or None
    # ocr-core-quality R-2: the vision budget comes from the kb.ocr.* settings. Pixels are
    # unknown here (the server fetches the urls itself) ⇒ the regular-image budget.
    call_image_tokens = None
    if call_images:
        from services.runtime.ai.image_budget import image_tokens_for
        call_image_tokens = image_tokens_for(None)

    svc = service or LLMService()
    resp = svc.complete(
        feature="evaluate",
        system_prompt=_build_system_prompt(rubric),
        user_prompt=_build_user_prompt(text, rubric, intent, facts),
        model_tier=call_tier,
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=max_tokens,
        cache_static=False,
        metadata=metadata,
        images=call_images,
        image_tokens=call_image_tokens,
    )
    ev = _normalise(_parse_judgement(resp.text), rubric, intent)
    return _apply_autopass_gating(ev, rubric, facts)


def _apply_autopass_gating(ev: dict[str, Any], rubric: RubricConfig,
                           facts: ConversationFacts) -> dict[str, Any]:
    """Deterministically clear violations for steps the conversation structure says
    should AUTO-PASS (customer already provided the info / flow never reached the
    step). This enforces the rubric's own written auto-pass rules in code instead of
    trusting the LLM to apply them (round-1 showed it over-penalised these)."""
    if getattr(rubric, "mode", "additive") != "deduction":
        return ev
    per_step = ev.get("per_step") or {}
    for s in rubric.steps:
        if not (getattr(s, "stage_gated", False) or getattr(s, "auto_pass_keywords", None)):
            continue
        cell = per_step.get(s.id)
        if not cell or not cell.get("violations"):
            continue
        ap, reason = should_autopass(s, facts)
        if ap:
            cell["violations"] = []
            cell["reason"] = reason
    return ev


def score_conversation(
    text: str,
    rubric: RubricConfig,
    *,
    tier: str = "standard",
    intent: str | None = None,
    service: Any = None,
    metadata: dict | None = None,
) -> ScoreResult:
    """End-to-end: LLM judge (:func:`evaluate_rubric`) → deterministic
    :func:`aggregate` → :class:`ScoreResult`."""
    ev = evaluate_rubric(text, rubric, tier=tier, intent=intent, service=service, metadata=metadata)
    return aggregate(
        rubric=rubric,
        intent=ev["intent"],
        per_step=ev["per_step"],
        communication_deduction=ev["communication_deduction"],
        critical_pct=ev["critical_pct"],
        critical_reason=ev["critical_reason"],
    )


__all__ = ["evaluate_rubric", "score_conversation", "EvaluateParseError"]
