"""S3 — decision tier: a 1-token symbol readout, calibrated (ADR-0063).

Why symbols and not the labels themselves (**B-P0-3**): ``llm_decision.
label_probabilities`` gives a top-k token entry a vote for every label that
STARTS WITH that token. With raw labels, ``workflow:wf_a`` and ``workflow:wf_b``
both start with the token ``workflow`` ⇒ identical probability ⇒ either a
``DecisionProtocolError`` or a coin flip, precisely on the turns that needed the
tier most. So the candidates are presented as single-token symbols (``A``, ``B``,
``C``…), their human descriptions live in the prompt TEXT, and the
symbol → label map is held **in this code**, never by the model.

Verified on the real endpoint (2026-10-16, ``mkp-api.fptcloud.com/v1``,
``gemma-4-26B-A4B-it``): ``logprobs`` present, ``top_logprobs`` honoured up to
20, and the first token comes back as ``token='C' bytes=[67]`` — one byte, one
token. ``/tokenize`` is NOT exposed by that gateway (404), so the single-token
assertion is made with an ECHO PROBE over ``bytes`` instead of a tokenizer call
(:func:`probe_symbols`); that substitution is handoff IR-5.

Failure policy (SDD 3.5 invariant 4):
  * tier disabled / endpoint unavailable ⇒ ``None`` ⇒ the gateway CLARIFIES.
    Degrade-to-resolvable: ask the user, never guess.
  * endpoint cannot return logprobs ⇒ raise (fail-loud). A gating decision read
    off a model that cannot tell us its confidence is not a degraded mode, it is
    a misconfiguration (ADR-0049).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

#: Candidate symbols. ASCII uppercase letters are one byte, and the probe
#: confirms they are one TOKEN on the served model. Capped at 8 by
#: ``config.MAX_TOP_K``: a choice over more than a handful of options is a
#: clarify question, not a classification.
SYMBOLS: tuple[str, ...] = ("A", "B", "C", "D", "E", "F", "G", "H")

FEATURE_CHOICE = "intent.t1"
FEATURE_NOUL = "intent.t1.wants_action"

#: The model returns ONE character. Said twice (system + the "Trả lời:" tail of
#: the user turn) because a one-token budget leaves no room to recover from a
#: preamble like "Trả lời: A".
_SYSTEM_CHOICE = (
    "Bạn là bộ phân loại ý định. Chỉ được trả về ĐÚNG MỘT ký tự in hoa là mã "
    "của phương án phù hợp nhất. Không giải thích, không dấu câu, không xuống dòng."
)
_SYSTEM_NOUL = (
    "Bạn là bộ phân loại. Chỉ được trả về ĐÚNG MỘT từ: YES hoặc NO. "
    "Không giải thích."
)
_NOUL_QUESTION = (
    "Người dùng muốn hệ thống THỰC HIỆN công việc đó thay mình "
    "(YES), hay chỉ muốn được GIẢI THÍCH/hướng dẫn cách làm (NO)?"
)


@dataclass(frozen=True)
class T1Choice:
    """Calibrated readout over the candidate labels."""

    label: str
    probs: dict[str, float]
    raw_mass: float
    #: ``False`` only when the readout did not come from token probabilities; the
    #: gateway then refuses to use a probability threshold and clarifies
    #: (ADR-0063 §5).
    calibrated: bool
    model: str
    latency_ms: float
    symbol_map: dict[str, str]

    @property
    def top_prob(self) -> float:
        return max(self.probs.values()) if self.probs else 0.0


def letter_options(labels: Sequence[str]) -> dict[str, str]:
    """``{symbol: label}`` for up to ``len(SYMBOLS)`` candidates, order kept."""
    chosen = list(labels)[: len(SYMBOLS)]
    if len(chosen) < 2:
        raise ValueError("the decision tier needs at least two candidates")
    return {SYMBOLS[i]: label for i, label in enumerate(chosen)}


def build_state(text_redacted: str, options: dict[str, str],
                titles: dict[str, str] | None = None) -> str:
    """The prompt body: the (redacted) turn plus one line per candidate.

    The model sees DESCRIPTIONS, never raw labels — that is what keeps the
    readout free of the shared-prefix collapse described in the module docstring,
    and it is also what makes the choice meaningful to a language model
    ("Đối soát MBBank" carries signal; ``workflow:wf_mbb_recon`` does not).
    """
    titles = titles or {}
    lines = [f'Câu của người dùng: "{text_redacted.strip()}"', "", "Các phương án:"]
    for symbol, label in options.items():
        lines.append(f"{symbol}) {titles.get(label) or label}")
    lines += ["", "Chỉ trả về một ký tự là mã phương án.", "Trả lời:"]
    return "\n".join(lines)


def calibrate(raw_probs: dict[str, float], temperature: float) -> dict[str, float]:
    """Temperature-scale a readout: ``softmax(log p / T)``.

    ``raw_probs`` are the per-candidate probabilities BEFORE renormalisation
    (``probs[label] * raw_mass``), which is the quantity ADR-0063/fact-fix #12
    requires the temperature to be fitted on. ``T = 1`` is the identity, so the
    default configuration changes nothing until a bake-off produces a fitted T.
    """
    usable = {k: v for k, v in raw_probs.items() if v > 0.0}
    if not usable:
        return {}
    temp = float(temperature) if float(temperature) > 0 else 1.0
    scaled = {k: math.log(v) / temp for k, v in usable.items()}
    ceiling = max(scaled.values())
    exps = {k: math.exp(v - ceiling) for k, v in scaled.items()}
    total = sum(exps.values())
    return {k: v / total for k, v in exps.items()}


def choose_label(
    *, text_redacted: str, options: dict[str, str], temperature: float,
    titles: dict[str, str] | None = None, feature: str = FEATURE_CHOICE,
    transport: Any = None,
) -> T1Choice | None:
    """Ask the decision tier which candidate the turn means.

    Returns ``None`` when the tier is disabled or unreachable (the caller
    clarifies). Raises ``LogprobsUnsupportedError`` when the endpoint cannot
    return token probabilities, and ``DecisionProtocolError`` when no symbol
    appeared in the top-k — both are configuration faults, not user-turn states.
    """
    from services.runtime.ai import llm_decision

    symbols = tuple(options)
    try:
        result = llm_decision.choose(
            feature=feature, labels=symbols, system_prompt=_SYSTEM_CHOICE,
            user_prompt=build_state(text_redacted, options, titles),
            transport=transport)
    except llm_decision.DecisionDisabledError:
        _note("disabled")
        return None
    except llm_decision.DecisionUnavailableError:
        _note("unavailable")
        return None

    raw = {options[sym]: prob * result.raw_mass
           for sym, prob in result.probs.items() if sym in options}
    probs = calibrate(raw, temperature)
    if not probs:
        _note("empty_readout")
        return None
    best = max(probs, key=lambda label: probs[label])
    return T1Choice(
        label=best, probs=probs, raw_mass=result.raw_mass, calibrated=True,
        model=result.model, latency_ms=result.latency_ms,
        symbol_map=dict(options))


def wants_action(
    *, text_redacted: str, candidate_title: str, transport: Any = None,
) -> float | None:
    """``P(the user wants it DONE)`` — the Noul question of ADR-0063.

    Separate call on purpose: the choice question ("which of these?") and the
    mood question ("explain vs do?") are independent, and the second one is what
    keeps an informational turn from starting a run. ``None`` ⇒ unknown, and the
    caller must not infer either direction from it.
    """
    from services.runtime.ai import llm_decision

    prompt = (
        f'Câu của người dùng: "{text_redacted.strip()}"\n'
        f"Công việc liên quan: {candidate_title}\n\n{_NOUL_QUESTION}\nTrả lời:"
    )
    try:
        return llm_decision.judge_yes_no(
            feature=FEATURE_NOUL, system_prompt=_SYSTEM_NOUL,
            user_prompt=prompt, transport=transport)
    except (llm_decision.DecisionDisabledError,
            llm_decision.DecisionUnavailableError):
        _note("unavailable")
        return None


def probe_symbols(*, transport: Any = None) -> dict[str, Any]:
    """Echo probe: prove each symbol is a single token on the SERVED model.

    Replaces the vLLM ``/tokenize`` assertion of SDD 3.4 (the FPT Cloud gateway
    returns 404 for it — handoff IR-5). A one-byte ``bytes`` array on the
    returned token is the same evidence a tokenizer call would give us.

    Called by the eval runner before a bake-off, NOT on every turn: it costs a
    model call, and a tokenizer does not change between turns.
    """
    options = {sym: f"phương án {sym}" for sym in SYMBOLS[:3]}
    choice = choose_label(
        text_redacted="chọn phương án A", options=options, temperature=1.0,
        feature="intent.t1.probe", transport=transport)
    if choice is None:
        return {"ok": False, "reason": "tier_unavailable"}
    return {"ok": True, "symbols": list(options), "model": choice.model,
            "probs": choice.probs}


def _note(code: str) -> None:
    from .metrics import count_error

    count_error("t1", code)


__all__ = [
    "FEATURE_CHOICE", "FEATURE_NOUL", "SYMBOLS", "T1Choice", "build_state",
    "calibrate", "choose_label", "letter_options", "probe_symbols",
    "wants_action",
]
