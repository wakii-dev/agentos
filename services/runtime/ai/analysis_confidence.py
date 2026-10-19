"""Grounded analyze-phase confidence — derive the "Độ tin cậy" headline from the
ACTUAL extracted analysis STRUCTURE, not the LLM's free-floating self-report.

Why this exists (UX trust, root-cause fix)
------------------------------------------
``submit_analysis`` makes the model emit a ``confidence`` number (``job_analyzer``
``ANALYSIS_TOOL_SCHEMA``). That field is the LLM's *gut feel* — it is uncorrelated
with whether the extraction is actually faithful and buildable. In the wild it read
**20%** for uc10 even though the extraction was complete and correct, and a sub-0.6
self-score wrongly triggered the "switch to manual mode" recommendation.

The fix is the SAME principle as :func:`intake_mapper.overall_confidence`: judge the
RESULT, not the model's opinion of itself. Here we have no per-element mapping
confidences yet (intake extraction is a later, separate lane), so we score the
analysis the LLM *did* produce by how CONCRETE and BUILDABLE it is:

  * **data sources** — a job grounded in named, typed sources is real work, not vapor.
  * **operations** — ``detailed_operations`` whose ``kind`` is a real registry verb
    AND that carry a concrete ``params_sketch`` are buildable; a bare label is not.
  * **process structure** — business rules / decision points / human gates evidence
    that the model understood the process, not just echoed a sentence.

Properties (mirrors overall_confidence's intent):
  * A faithful uc10-like analysis (sources + concrete ops) reads HIGH (≥0.7).
  * A genuinely thin result (no sources, no concrete ops) reads LOW.
  * Pure + deterministic, no I/O — safe to call on every analyze.

This module is the SINGLE owner of the formula so the badge, the manual-mode
recommendation, and the unit tests all agree.
"""
from __future__ import annotations

from typing import Any

# The registry verbs an op `kind` can name. An op whose kind is one of these is a
# real, buildable operation; anything else is a vague label the engine can't run.
# Kept in sync with ANALYSIS_TOOL_SCHEMA.detailed_operations[].kind (+ aggregate,
# which the prompt allows as an alias the mapper folds into transform).
_BUILDABLE_OP_KINDS = frozenset(
    {"merge", "transform", "reconcile", "detect", "report", "fetch", "aggregate"}
)

# Weights for the three structural signals. They sum to 1.0 so the headline is a
# clean 0..1 representative score. Operations dominate because a concrete op-chain
# is the strongest evidence the work is buildable; sources are the next-strongest
# (real inputs exist); process structure is supporting evidence.
_W_OPERATIONS = 0.55
_W_SOURCES = 0.30
_W_STRUCTURE = 0.15

# Saturation points: the score for a signal reaches its full weight once it has at
# least this many concrete items. We don't reward "more" past the point a job is
# clearly grounded — a 1-source / 1-op job that is concrete is already buildable.
_SOURCES_SATURATE_AT = 2
_OPS_SATURATE_AT = 2
_STRUCTURE_SATURATE_AT = 3  # business rules + decision points + human gates combined

# Headline floor for a BUILDABLE extraction. A chain becomes buildable once it has at
# least one concrete OPERATION (an op is the unit of executable work) — that should not
# read as the bottom-tier "go manual" red just because the other signals are sparse. The
# floor is gated on a concrete op (NOT merely a named source): a source-with-no-op is the
# START of a chain, not a buildable one, so it computes its natural (lower) weighted score
# and CAN fall below 0.6 — letting the manual-mode recommendation fire honestly. Genuinely
# thin results (nothing concrete at all) read low, as intended.
_GROUNDED_FLOOR = 0.62


def _is_concrete_op(op: Any) -> bool:
    """An op is concrete (buildable) when its ``kind`` is a real registry verb.

    A non-empty ``params_sketch`` is a stronger signal still, but a bare-kind op
    from a faithful analysis is already buildable (the spec-builder fills sensible
    defaults), so kind-membership is the floor for "concrete". We do NOT require
    params here — that would punish the mock + terse-but-correct analyses.
    """
    if not isinstance(op, dict):
        return False
    kind = op.get("kind")
    return isinstance(kind, str) and kind.strip().lower() in _BUILDABLE_OP_KINDS


def _has_params(op: Any) -> bool:
    """True when the op carries a non-empty params_sketch (extra-concrete)."""
    return (
        isinstance(op, dict)
        and isinstance(op.get("params_sketch"), dict)
        and bool(op["params_sketch"])
    )


def _saturating(count: int, saturate_at: int) -> float:
    """Map an item count to a 0..1 sub-score that reaches 1.0 at ``saturate_at``."""
    if saturate_at <= 0:
        return 1.0
    return min(1.0, max(0, count) / saturate_at)


def grounded_analyze_confidence(analysis: dict[str, Any]) -> float:
    """Derive the grounded analyze headline (0..1) from the analysis STRUCTURE.

    Replaces the LLM self-reported ``confidence`` as the trust signal. HIGH when the
    extraction is concrete + buildable (named sources + a real op-chain), LOW when it
    is genuinely thin. Pure + deterministic.
    """
    if not isinstance(analysis, dict):
        return 0.0

    sources = analysis.get("data_sources") or []
    ops = analysis.get("detailed_operations") or []
    rules = analysis.get("business_rules") or []
    decisions = analysis.get("decision_points") or []
    gates = analysis.get("human_gates") or []

    src_count = sum(
        1 for s in sources if isinstance(s, dict) and str(s.get("name") or "").strip()
    )
    concrete_ops = [o for o in ops if _is_concrete_op(o)]
    op_count = len(concrete_ops)
    structure_count = (
        sum(1 for r in rules if isinstance(r, dict))
        + sum(1 for d in decisions if isinstance(d, dict))
        + sum(1 for g in gates if isinstance(g, dict))
    )

    # Nothing concrete at all → genuinely thin. Read low (the LLM self-score for an
    # empty analysis is ~0.3; we return 0 so the manual-mode recommendation fires
    # for the RIGHT reason — a thin result — not a low gut-feel on a good one).
    if src_count == 0 and op_count == 0:
        return 0.0

    ops_sub = _saturating(op_count, _OPS_SATURATE_AT)
    src_sub = _saturating(src_count, _SOURCES_SATURATE_AT)
    struct_sub = _saturating(structure_count, _STRUCTURE_SATURATE_AT)

    score = _W_OPERATIONS * ops_sub + _W_SOURCES * src_sub + _W_STRUCTURE * struct_sub

    # Bonus: ops that carry explicit params_sketch are extra-buildable. Nudge the
    # headline up a little (bounded) so a fully-parameterised chain (uc10-like) clears
    # the HIGH tier comfortably. Never lets a thin result inflate (guarded above).
    if op_count:
        params_frac = sum(1 for o in concrete_ops if _has_params(o)) / op_count
        score = min(1.0, score + 0.05 * params_frac)

    # Floor: a BUILDABLE extraction (≥1 concrete op) is at least partially grounded —
    # keep it out of the bottom "go manual" tier. A source-with-no-op is NOT floored:
    # it computes its natural (lower) score and may fall below 0.6, so the manual-mode
    # recommendation can fire honestly when no executable work was extracted yet.
    if op_count >= 1:
        score = max(score, _GROUNDED_FLOOR)
    return round(min(1.0, score), 3)


def apply_grounded_confidence(analysis: dict[str, Any]) -> dict[str, Any]:
    """Demote the LLM self-score and promote the GROUNDED headline, IN PLACE.

    The SINGLE owner of the demotion contract so every producer of an analysis —
    the first analyze (``job_analyzer``), the HTTP refine (``analysis_refiner``) and
    the chat refine (``chat_worker_tools``) — applies it identically. Open-coding the
    same three writes at each site is the D-5 drift class: a contract change (e.g. a
    new ``confidence_source`` field) would silently go stale at the sites that forgot
    to mirror it. Routing all three through here makes that impossible.

    Mutates and returns ``analysis``:
      * ``llm_self_confidence`` ← the model's raw ``confidence`` gut-feel (audit only);
      * ``grounded_confidence`` ← the structure-derived headline;
      * ``confidence``          ← repointed at the grounded number (the field the FE
        badge + every downstream consumer read).

    A non-dict is returned untouched (mirrors ``grounded_analyze_confidence``'s
    defensive contract — a malformed payload must never raise here)."""
    if not isinstance(analysis, dict):
        return analysis
    grounded = grounded_analyze_confidence(analysis)
    analysis["llm_self_confidence"] = analysis.get("confidence")
    analysis["grounded_confidence"] = grounded
    analysis["confidence"] = grounded
    return analysis
