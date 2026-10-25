"""Stage B — the decision model picks ONE letter from the Stage-A shortlist (R-6, R-6b).

The model never sees the registry: it sees the turn plus at most 7 options from
:func:`.stage_a.shortlist` and the reserved last option "Không phương án nào phù hợp".
Each option is one line — the approved capability card's title
(:func:`services.runtime.capabilities.card_render.option_title`) when there is one,
else the RBAC title :class:`.context.AllowedLabels` already carries. The 1-token
symbol readout, its logprobs and the temperature calibration are the existing
:func:`.decision.choose_label` (one decision-tier path, ADR-0063); this module only
chooses WHAT is offered and how the calibrated confidence is banded:

* ``top ≥ t1_min_prob``                 ⇒ ``route`` the chosen label;
* ``t1_clarify_floor ≤ top < t1_min_prob`` ⇒ ``clarify`` with the top-3 chips;
* ``top < t1_clarify_floor`` or "none"  ⇒ ``low``: KB for a question, else clarify.

A ``route`` pick that is effectful must also pass the ONE effectful-margin rule
(:func:`.stage_a_decide.effectful_rival`, same rule Stage A applies) — else
``clarify(reason="effectful_margin")`` with the pick + the non-run reading + KB (on a
question turn: ``route`` to the KB, as Stage A does with the tier off).

Tier disabled — or the tenant key ``intent.decision_enabled`` off
(:func:`decision_enabled`) ⇒ this module is never called (Stage A decides alone, R-0). Tier
enabled but the call fails ⇒ ``tier_unavailable`` clarify + metric (degrade
fail-loud, never a silent fall to KB).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .config import IntentSettings
from .labels import FALLBACK_LABEL
from .stage_a import Scored

logger = logging.getLogger("agentos.runtime.intent.stage_b")

#: The reserved "none of these" option (same token as the card renderer's).
NONE_LABEL = "none"
NONE_TITLE = "Không phương án nào phù hợp"
#: Real options handed to the model (the last symbol is reserved for "none").
MAX_OPTIONS = 7

BAND_ROUTE = "route"
BAND_CLARIFY = "clarify"
BAND_LOW = "low"

_APPROVED_TITLES_SQL = """
    SELECT label, body FROM capability_cards
    WHERE tenant_id = %(tenant)s AND status = 'approved' AND label = ANY(%(labels)s)
"""


@dataclass(frozen=True)
class StageBResult:
    """What Stage B concluded. ``label`` is set for ``route``; ``chips`` for clarify."""

    band: str
    label: str = ""
    chips: tuple[str, ...] = ()
    reason: str = ""
    payload: dict[str, Any] | None = field(default=None)


def tier_enabled() -> bool:
    """``True`` when a decision model is configured (``LLM_DECISION_ENABLED``)."""
    from services.runtime.ai import llm_decision

    return bool(llm_decision.enabled())


def decision_enabled(settings: IntentSettings) -> bool:
    """Stage B runs for this turn: the tenant switched it on (``intent.decision_enabled``,
    T-21) AND a decision model is deployed. Either off ⇒ Stage A decides alone (R-0)."""
    return bool(settings.decision_enabled) and tier_enabled()


def option_labels(short: Sequence[Scored], *, drop_status: bool = False) -> list[str]:
    """Shortlist labels offered to the model, Stage-A order, KB always present.

    ``drop_status``: a COMMAND is never a progress question (those were resolved by
    the status mood marker before Stage B), so the read-only ``status:*`` twins that
    share the workflow's name are not offered (intent golden 2026-10-20).
    """
    labels = [c.label for c in short
              if not (drop_status and c.label.startswith("status"))]
    labels = [lab for lab in labels if lab != FALLBACK_LABEL][: MAX_OPTIONS - 1]
    labels.append(FALLBACK_LABEL)
    return labels


def card_titles(conn: Any, *, tenant_id: str, labels: Sequence[str],
                mode: str = "vi") -> dict[str, str]:
    """``{label: option line}`` from APPROVED capability cards (unreviewed text never
    reaches the model, B 2026-10-24). A read failure degrades to ``{}`` — the RBAC
    titles are then used — and is counted, never silent."""
    if conn is None or not labels:
        return {}
    from services.runtime.capabilities.card_render import option_title

    from .metrics import count_error

    try:
        with conn.transaction():  # savepoint: a failed read must not abort the turn's tx
            with conn.cursor() as cur:
                cur.execute(_APPROVED_TITLES_SQL, {"tenant": tenant_id, "labels": list(labels)})
                rows = list(cur.fetchall())
    except Exception as exc:  # noqa: BLE001 - descriptions only; degrade + metered
        count_error("stage_b", "card_titles")
        logger.warning("capability card titles unavailable (tenant %s): %s", tenant_id, exc)
        return {}
    out: dict[str, str] = {}
    for row in rows:
        try:
            out[str(row["label"])] = option_title(row["body"], mode)
        except ValueError:
            count_error("stage_b", "card_render")
    return out


def none_title(mode: str = "vi") -> str:
    """The reserved "none of these" line in the tenant's card language (same text the
    card renderer ends a shortlist with)."""
    from services.runtime.capabilities.card_render import NONE_TEXT

    if mode == "bilingual":
        return f"{NONE_TEXT['vi']} / {NONE_TEXT['en']}"
    return NONE_TEXT.get(mode, NONE_TITLE)


def band(probs: Mapping[str, float], settings: IntentSettings, *, calibrated: bool = True
         ) -> tuple[str, str]:
    """``(band, label)`` for a calibrated readout (pure). ``label`` = the argmax."""
    if not probs or not calibrated:
        return BAND_CLARIFY, ""
    best = max(probs, key=lambda lab: (probs[lab], lab == FALLBACK_LABEL))
    top = float(probs[best])
    if best == NONE_LABEL or top < settings.t1_clarify_floor:
        return BAND_LOW, best
    if top < settings.t1_min_prob:
        return BAND_CLARIFY, best
    return BAND_ROUTE, best


def top_chips(probs: Mapping[str, float], n: int = 3) -> tuple[str, ...]:
    """The ``n`` most probable real options, then the KB chip."""
    ranked = sorted((lab for lab in probs if lab not in (NONE_LABEL, FALLBACK_LABEL)),
                    key=lambda lab: (-probs[lab], lab))
    return tuple(ranked[:n]) + (FALLBACK_LABEL,)


def effectful_hold(label: str, short: Sequence[Scored], probs: Mapping[str, float],
                   settings: IntentSettings) -> tuple[str, ...] | None:
    """Clarify chips when the model's (effectful) pick fails THE effectful-margin rule
    (:func:`.stage_a_decide.effectful_rival`) on the Stage-A shortlist scores or on
    its own calibrated probabilities; ``None`` when the pick may route. Pure."""
    from .stage_a_decide import effectful_chips, effectful_rival

    stage_a_scores: dict[str, float] = {}
    for cand in short:
        stage_a_scores.setdefault(cand.label, cand.score)
    for evidence in (stage_a_scores, probs):
        rival = effectful_rival(label, evidence, settings.effectful_margin)
        if rival is not None:
            return effectful_chips(short, label, rival)
    return None


def run(conn: Any, *, tenant_id: str, text_redacted: str, short: Sequence[Scored],
        titles: Mapping[str, str], settings: IntentSettings, is_question: bool,
        drop_status: bool = False, transport: Any = None) -> StageBResult:
    """Ask the decision model; band its calibrated answer (see module docstring)."""
    from services.runtime.capabilities.card_render import prompt_hash

    from . import decision as t1

    labels = option_labels(short, drop_status=drop_status)
    mode = settings.card_language_mode
    merged = {**dict(titles), **card_titles(conn, tenant_id=tenant_id, labels=labels,
                                            mode=mode)}
    merged[NONE_LABEL] = none_title(mode)
    options = t1.letter_options(labels + [NONE_LABEL])
    prompt = t1.build_state(text_redacted, options, merged)
    choice = t1.choose_label(text_redacted=text_redacted, options=options,
                             temperature=settings.t1_temperature_choice, titles=merged,
                             transport=transport)
    if choice is None:
        return StageBResult(BAND_CLARIFY, reason="tier_unavailable",
                            chips=tuple(lab for lab in labels if lab != FALLBACK_LABEL)[:3]
                            + (FALLBACK_LABEL,))
    payload = {"model": choice.model, "probs": choice.probs, "raw_mass": choice.raw_mass,
               "calibrated": choice.calibrated, "latency_ms": round(choice.latency_ms, 1),
               "symbol_map": choice.symbol_map, "prompt_hash": prompt_hash(prompt)}
    which, label = band(choice.probs, settings, calibrated=choice.calibrated)
    if which == BAND_ROUTE:
        held = effectful_hold(label, short, choice.probs, settings)
        if held is not None and is_question:
            # A QUESTION whose run reading is not separated from a non-run one is
            # answered from the documents — the tier-off decision for the same turn
            # (stage_a_decide: asks_about ⇒ KB), deterministic, no mood readout needed.
            return StageBResult(BAND_ROUTE, label=FALLBACK_LABEL, payload=payload,
                                reason="effectful_margin")
        if held is not None:
            return StageBResult(BAND_CLARIFY, chips=held, reason="effectful_margin",
                                payload=payload)
        return StageBResult(BAND_ROUTE, label=label, payload=payload)
    if which == BAND_CLARIFY:
        return StageBResult(BAND_CLARIFY, chips=top_chips(choice.probs),
                            reason="low_confidence", payload=payload)
    if is_question:
        return StageBResult(BAND_ROUTE, label=FALLBACK_LABEL, payload=payload,
                            reason="stage_b_none" if label == NONE_LABEL else "stage_b_low")
    return StageBResult(BAND_CLARIFY, chips=top_chips(choice.probs),
                        reason="stage_b_none" if label == NONE_LABEL else "stage_b_low",
                        payload=payload)


__all__ = [
    "BAND_CLARIFY", "BAND_LOW", "BAND_ROUTE", "MAX_OPTIONS", "NONE_LABEL", "NONE_TITLE",
    "StageBResult", "band", "card_titles", "decision_enabled", "effectful_hold",
    "none_title",
    "option_labels", "run",
    "tier_enabled",
    "top_chips",
]
