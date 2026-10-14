"""Group-key reconcile + grouping-intent guard — a group/aggregate MEANT to group can
never silently emit a single global-sum row.

GENERIC tier (architecture-conformance §1): no use-case symbol, no per-case key. The
reported case (a tax reconciliation grouped "…theo từng shop" whose built aggregate lost
its ``group_by``) is only a TEST of these two structural rules:

D1 — :func:`reconcile_group_by_from_intake`  (deterministic auto-reconcile via provenance)
    At activate — where BOTH the session's ``intake_spec`` and the activated ``agent_specs``
    are reachable — restore an aggregate op whose ``group_by`` is EMPTY from the intake
    transform it descends from (``op.provenance.intake_idx`` → ``intake.transforms[idx].by``).
    The structured intake is the COLUMN-RESOLVED source of truth (the mapper bound the real
    header), so a dropped/stale key is recovered deterministically. CONSERVATIVE: only FILLS
    an empty ``group_by``; NEVER overrides a non-empty one; NEVER invents a key absent from
    the intake; only acts on an INTAKE-lane op (``entry_mode == 'intake'``) because only that
    lane's ``intake_idx`` indexes ``intake.transforms`` (the analysis lane's indexes its own
    chain — a different space).

D2 — :func:`spec_grouping_intent` / :func:`has_grouping_intent`  (the fail-loud signal)
    The deterministic "this aggregate is MEANT to group" predicate the contract gate reads
    to FAIL LOUD when ``group_by`` is still empty after D1. Generic wording markers over the
    agent mission/title/op-descriptions. A genuine GLOBAL aggregate (no grouping wording) is
    NOT flagged — so a legitimate global total still passes.

Leaf module: imports ONLY ``intake_schema`` (the verb→primitive SoT) + ``work_chain`` (the
entry-mode tag). It does NOT import ``contract_validator`` / ``spec_workflow`` /
``activate_flow`` (which import THIS), so the dependency edge is one-way + cycle-free. Pure
+ deterministic, no I/O.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .intake_schema import TRANSFORM_OP_TO_PRIMITIVE
from .work_chain import ENTRY_MODE_INTAKE

logger = logging.getLogger("agentops.runtime.ai.group_key_reconcile")

#: GENERIC grouping-intent markers (lower-cased substring match over agent text). A team
#: whose aggregate is meant to produce ONE ROW PER KEY says so in its mission/description:
#: VI ``theo từng`` / ``nhóm theo`` / ``từng <X>`` / ``mỗi <X>``, EN ``group by`` / ``per <X>``
#: / ``for each``. Matched ACCENT-EXACT (no folding) so the VI total word ``tổng`` (t-ổ-n-g)
#: never collides with the grouping word ``từng`` (t-ừ-n-g). NOT a use-case marker — it is the
#: linguistic signal of per-group intent, independent of any domain/column.
_GROUPING_INTENT_MARKERS: tuple[str, ...] = (
    "theo từng",
    "nhóm theo",
    "từng ",
    "mỗi ",
    "group by",
    "grouped by",
    "for each",
    "by each",
)

#: ``per`` is a grouping marker ONLY as a WHOLE word ("sum per shop") — matched with word
#: boundaries so it never false-fires INSIDE ``super``/``hyper``/``paper``/``proper``/``upper``.
#: A bare substring ``"per "`` would otherwise wrongly flag a LEGITIMATE global aggregate whose
#: mission merely contains such a word, and (with an empty group_by) BLOCK it at the D2 gate —
#: the exact "don't false-block a global aggregate" hazard. ``\b`` is ASCII-boundary, which is
#: correct here: ``per`` is all-ASCII and the surrounding chars decide the boundary.
_PER_WORD = re.compile(r"\bper\b")


def has_grouping_intent(text: Any) -> bool:
    """Whether free text expresses an intent to group/aggregate PER a key (vs a single global
    total). Deterministic scan over :data:`_GROUPING_INTENT_MARKERS` (case-folded, accent-exact)
    plus the word-bounded ``per`` marker. Non-string / empty → ``False``."""
    if not isinstance(text, str) or not text.strip():
        return False
    t = text.lower()
    if any(marker in t for marker in _GROUPING_INTENT_MARKERS):
        return True
    return bool(_PER_WORD.search(t))


def spec_grouping_intent(spec: Any, *, extra_text: str = "") -> bool:
    """Whether an ``agent_spec`` (its mission/title/description + each op's description) — plus
    an optional ``extra_text`` (e.g. the built step's title) — expresses grouping intent.

    The mission is where the analyst's "…theo từng shop" wording lands (the composer copies
    the op description into the mission), so it is the primary signal. Generic + pure; reused
    by the contract gate (D2). A non-dict spec falls back to scanning ``extra_text`` only."""
    if not isinstance(spec, dict):
        return has_grouping_intent(extra_text)
    parts = [
        str(spec.get("mission") or ""),
        str(spec.get("title") or ""),
        str(spec.get("description") or ""),
        str(extra_text or ""),
    ]
    for op in spec.get("operations") or []:
        if isinstance(op, dict):
            parts.append(str(op.get("description") or ""))
    return has_grouping_intent(" ".join(parts))


def is_empty_group_by(params: Any) -> bool:
    """Whether an aggregate op's ``group_by`` is ABSENT or EMPTY (the drop signature). A
    present non-empty list is NOT empty. Tolerant of a non-dict params (treated as empty)."""
    if not isinstance(params, dict):
        return True
    gb = params.get("group_by")
    if gb is None or gb == "" or gb == []:
        return True
    return False


def _intake_group_key(intake: dict, intake_idx: int) -> list[str]:
    """The non-empty group key of the intake transform at ``intake_idx`` IFF that transform
    maps to the ``aggregate`` primitive; else ``[]``.

    Reads the intake group's key the SAME way the builder lowers it
    (``_intake_build_transforms._build_transform_op``: ``params.by`` OR ``params.group_by``),
    so the restored value is byte-identical to what a fresh ``build_from_mapped`` would emit.
    Order-stable, deduped, string-only. Pure; never raises."""
    transforms = intake.get("transforms") if isinstance(intake, dict) else None
    if not isinstance(transforms, list) or not (0 <= intake_idx < len(transforms)):
        return []
    tr = transforms[intake_idx]
    if not isinstance(tr, dict):
        return []
    verb = str(tr.get("op") or "").strip()
    # GENERIC: the verb→primitive SoT decides "is this a grouping transform", not a literal
    # "group" check — so any future verb that lowers to aggregate is covered automatically.
    if TRANSFORM_OP_TO_PRIMITIVE.get(verb) != "aggregate":
        return []
    params = tr.get("params") if isinstance(tr.get("params"), dict) else {}
    by = params.get("by")
    if by is None or by == []:
        by = params.get("group_by")
    if isinstance(by, str):
        by = [by]
    if not isinstance(by, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for c in by:
        if isinstance(c, str) and c.strip() and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def reconcile_group_by_from_intake(
    agent_specs: Any, intake: Any
) -> tuple[list[dict], list[str]]:
    """D1 — restore each aggregate op's EMPTY ``group_by`` from the intake transform it
    descends from (``provenance.intake_idx`` → ``intake.transforms[idx].by``).

    Args:
        agent_specs: the activated agent_specs (a list of spec dicts).
        intake: the structured ``IntakeSchema`` dict (``intake_spec['intake']``) — the
            column-resolved SoT. A missing/odd intake makes this a no-op.

    Returns ``(specs, restored)``:
        * ``specs`` — the agent_specs with any restored ``group_by``. COPY-ON-WRITE: an
          unchanged spec is returned by identity; only a spec that gains a key is shallow-
          copied (the input objects are never mutated — important when the session store
          hands back a shared dict).
        * ``restored`` — the ``agent_id``\\ s whose ``group_by`` was restored (for the
          caller's audit log). Empty ⇒ nothing changed.

    CONSERVATIVE invariants (architecture-conformance — deterministic, no guessing):
        * only FILLS an empty ``group_by``; a non-empty one is left untouched;
        * only acts on an INTAKE-lane op (``provenance.entry_mode == 'intake'``);
        * only restores a key the intake transform ACTUALLY carries (never invents one).

    Pure + deterministic; never raises.
    """
    if not isinstance(agent_specs, list):
        return agent_specs if isinstance(agent_specs, list) else [], []
    intake_dict = intake if isinstance(intake, dict) else {}
    out: list[dict] = []
    restored: list[str] = []
    for spec in agent_specs:
        if not isinstance(spec, dict):
            out.append(spec)
            continue
        operations = spec.get("operations")
        if not isinstance(operations, list):
            out.append(spec)
            continue
        new_ops: list[Any] | None = None
        for idx, op in enumerate(operations):
            if not isinstance(op, dict) or op.get("kind") != "aggregate":
                continue
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            if not is_empty_group_by(params):
                continue  # never override a non-empty group_by
            prov = op.get("provenance") if isinstance(op.get("provenance"), dict) else {}
            if prov.get("entry_mode") != ENTRY_MODE_INTAKE:
                # Only the intake lane's intake_idx indexes intake.transforms[]; the analysis
                # lane indexes its own chain — restoring from intake there would be a guess.
                continue
            try:
                intake_idx = int(prov.get("intake_idx", -1))
            except (TypeError, ValueError):
                continue
            by = _intake_group_key(intake_dict, intake_idx)
            if not by:
                continue  # no key on the intake transform → nothing to restore (D2 may block)
            if new_ops is None:
                new_ops = [dict(o) if isinstance(o, dict) else o for o in operations]
            new_op = dict(new_ops[idx])
            new_op["params"] = {**(new_op.get("params") or {}), "group_by": list(by)}
            new_ops[idx] = new_op
            agent_id = str(spec.get("agent_id") or "?")
            restored.append(agent_id)
            logger.info(
                "group_key_reconcile: restored aggregate group_by=%s for agent %r from intake "
                "transform #%d (group_by was empty; the intake is the column-resolved SoT — a "
                "group meant to group will not silently emit a global sum)",
                by, agent_id, intake_idx,
            )
        out.append({**spec, "operations": new_ops} if new_ops is not None else spec)
    return out, restored


__all__ = [
    "has_grouping_intent",
    "spec_grouping_intent",
    "is_empty_group_by",
    "reconcile_group_by_from_intake",
]
