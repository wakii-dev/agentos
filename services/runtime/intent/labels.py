"""Open-label grammar for the shared Intent Gateway (R-14, SDD ch.3.4).

The v2 router (:mod:`services.runtime.ai.kb_answer_router`) carries a CLOSED set
of five labels baked into a module constant. That shape cannot express "run the
workflow the user owns" because the label set is only knowable per principal, at
request time. This module defines the OPEN grammar that replaces it:

    kb:<scope>          → kind kb_answer   (the KB cascade keeps owning the answer)
    workflow:<id>       → kind run_workflow
    skill:<type_id>     → kind run_skill
    action:<tool>       → kind action
    status:<id>         → kind status        (latest runs of ONE workflow; read-only)
    teach | brain       → kind teach / brain
    status              → kind status        (latest runs of the caller's workflows)
    sheet_read:<proposal> → kind sheet_page_read (read a web page per row of an
                          attached sheet; offered ONLY by the turn's context —
                          ``intent/sheet_page_read.py`` — never by the corpus)
    smalltalk | out_of_scope → kind kb_answer (END-TURN labels, canned reply)

``clarify`` is a KIND, never a label: nothing in the corpus is an example of
"be ambiguous", it is what the gateway RETURNS when it cannot decide.

There is deliberately **no ``agentic`` kind** (spec fact-fix #14, B dropped the
free-running loop design at OQ-5): a turn the gateway cannot compile becomes a
clarify question, never "hand it to a free-running loop".
"""
from __future__ import annotations

import re

#: Every ``JobPlan.kind`` the dispatch table (SDD 3.8) knows. A kind outside this
#: tuple is a programming error and fails loud in :mod:`.dispatch`.
KINDS: tuple[str, ...] = (
    "kb_answer", "run_workflow", "run_skill", "action", "teach", "brain",
    "status", "clarify", "sheet_page_read",
)

#: Labels that carry no reference (no ``prefix:ref`` split).
BARE_LABELS: tuple[str, ...] = (
    "teach", "brain", "status", "smalltalk", "out_of_scope",
)

#: Labels that END the turn with a canned reply, so a false hit REFUSES an
#: answerable question. They need a higher bar than ``tau_route`` — see
#: ``tau_short_circuit`` in :mod:`.config` (behaviour carried from
#: ``kb_answer_router.SHORT_CIRCUIT_INTENTS``, measured 2026-10-09).
END_TURN_LABELS: tuple[str, ...] = ("smalltalk", "out_of_scope")

#: Prefix → kind. ``kb:`` keeps the existing cascade; the rest are new surfaces.
_PREFIX_KIND: dict[str, str] = {
    "kb": "kb_answer",
    "workflow": "run_workflow",
    "skill": "run_skill",
    "action": "action",
    # spec tax-reconciliation-onboarding R-1: "how far has <workflow> got" is a
    # READ of the caller's own runs, never an effect — so it is its own kind and
    # ``is_effectful_prefix`` deliberately does not list it.
    "status": "status",
    # spec cowork-sheet-row-enrich: a run over the rows of an attached sheet. The ref is
    # the platform's proposal id, so the label names exactly the previewed work.
    "sheet_read": "sheet_page_read",
}

#: ``prefix:ref`` where ref is an id/scope/tool name. Deliberately strict: the
#: label is a KEY (it reaches SQL as a bound parameter and a metric label), so it
#: stays ASCII lowercase-ish and bounded (rules.md §13.1 identifiers).
_LABEL_RE = re.compile(
    r"^(kb|workflow|skill|action|status|sheet_read):[A-Za-z0-9][A-Za-z0-9._:+-]{0,118}$")

#: The fallback label when nothing reaches ``tau_route`` — the SAFE path: hand the
#: turn to the KB cascade, whose evidence gate + verifier can still refuse it.
FALLBACK_LABEL = "kb:default"


class LabelError(ValueError):
    """A label that does not satisfy the grammar (fail-loud, never guessed)."""


def is_valid_label(label: str) -> bool:
    """``True`` when ``label`` is a bare label or a well-formed ``prefix:ref``."""
    if label in BARE_LABELS:
        return True
    return bool(_LABEL_RE.match(label or ""))


def split(label: str) -> tuple[str, str]:
    """``label`` → ``(kind, target)``.

    ``target`` is the label itself (not just the ref) because the dispatch table
    and the audit row both want the full, unambiguous name; the ref is recovered
    with :func:`ref_of` where a bare id is needed.
    """
    if not is_valid_label(label):
        raise LabelError(f"not an intent label: {label!r}")
    if label in BARE_LABELS:
        return ("kb_answer" if label in END_TURN_LABELS else label), label
    prefix = label.split(":", 1)[0]
    return _PREFIX_KIND[prefix], label


def kind_of(label: str) -> str:
    """The ``JobPlan.kind`` a label compiles to."""
    return split(label)[0]


def ref_of(label: str) -> str:
    """The reference part of a ``prefix:ref`` label (``""`` for bare labels)."""
    if label in BARE_LABELS:
        return ""
    if not is_valid_label(label):
        raise LabelError(f"not an intent label: {label!r}")
    return label.split(":", 1)[1]


def is_effectful_prefix(label: str) -> bool:
    """``True`` for the label families that can CAUSE something to happen.

    Used by the T0/T1 mood rule (a question about a procedure is not a request to
    run it) and by the gate's default. ``kb:``/``teach``/``brain`` only ever read.
    """
    return label.startswith(("workflow:", "skill:", "action:", "sheet_read:"))


__all__ = [
    "BARE_LABELS", "END_TURN_LABELS", "FALLBACK_LABEL", "KINDS", "LabelError",
    "is_effectful_prefix", "is_valid_label", "kind_of", "ref_of", "split",
]
