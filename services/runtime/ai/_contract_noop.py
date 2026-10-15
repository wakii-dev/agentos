"""No-silent / unrefined-no-op DETECTOR (teams-unified-flow R-05, OQ-5).

The pure, deterministic predicate that decides whether a single op is a SYNTHESIZED
no-op placeholder the user has NOT refined — the "silent-green" class the coherence
audit (P2) named, where a scaffolded op (``expr: True`` / ``expr: False`` predicate, or
the ``needs_detail`` marker) would run as a no-op while readiness says "sẵn sàng".

Split out of ``contract_validator.py`` (the <500-LOC code guardrail) so the SAME detector
is reused by BOTH the activate/readiness contract gate (``contract_validator``) AND the
map_intake readiness mirror (``_intake_build_transforms``) WITHOUT either importing the
whole gate module — no duplicated no-op heuristic, no drift. Pure + deterministic, no I/O.

It mirrors (and HARDENS, from an FE-only warning to a backend gate) the needs-detail
check the v2 builder UI did (legacy ``services/ui``, not ported) + the no-op-predicate
case the spec calls out.
"""
from __future__ import annotations

from typing import Any, Callable

#: The exact no-op predicate sentinels the deterministic synthesizers emit as
#: "needs-detail" placeholders (``_synth_params`` detect default + transform drop_rows
#: default; ``operation_synthesizer._needs_detail_op``). A predicate normalised to one of
#: these means the op does NOTHING meaningful (``expr: True`` keeps everything, ``expr:
#: False`` drops/matches nothing) — i.e. it was scaffolded, never refined. SoT for the
#: gate; a pin test asserts the synth output is detected here, so a synthesizer change
#: cannot silently slip a no-op past the gate.
_NOOP_PREDICATES: frozenset[str] = frozenset({"expr: true", "expr: false"})

#: The U+26A0 warning sign the deterministic synthesizer prefixes a "needs_detail" op's
#: description with (the same ⚠ NEEDS_DETAIL data protocol the v2 builder UI used).
_NEEDS_DETAIL_PREFIX = "⚠"
_NEEDS_DETAIL_IDS = frozenset({"op_needs_detail", "needs_detail"})

#: filter-family rule types whose ONLY effect is a row predicate (so a no-op predicate
#: makes them no-op work). Any OTHER rule type (dedupe / cast / rename / derive …) is
#: meaningful work and disqualifies a transform from being a pure no-op.
_FILTER_RULE_TYPES: frozenset[str] = frozenset({"drop_rows", "keep_rows", "filter"})


def is_noop_predicate(predicate: Any) -> bool:
    """Whether ``predicate`` is one of the synthesized no-op sentinels (``expr: True`` /
    ``expr: False``) — case/whitespace tolerant. A no-op predicate keeps everything or
    matches nothing, i.e. it does no real work (a scaffold the user must refine)."""
    if not isinstance(predicate, str):
        return False
    return predicate.strip().lower() in _NOOP_PREDICATES


def is_unrefined_noop_op(op: dict) -> bool:
    """teams-unified-flow R-05 (OQ-5): whether ``op`` is a SYNTHESIZED no-op placeholder
    the user has NOT refined — the silent-green class the audit-P2 finding named.

    Mirrors (and HARDENS, from FE-warning to a backend gate) the needs-detail check the
    v2 builder UI did, plus the no-op-predicate case the spec calls out:

      * the explicit ``needs_detail`` detect marker — id ``op_needs_detail`` / ``needs_detail``
        or a description prefixed with the U+26A0 warning sign; OR
      * a ``detect`` op with at least one check, ALL of whose predicates are no-op
        sentinels (does nothing — it would "pass" every row); OR
      * a ``transform`` op whose rules are NON-EMPTY but EVERY rule is a no-op-predicated
        filter (``drop_rows`` / ``keep_rows`` / ``filter`` whose predicate is ``expr:
        True`` / ``expr: False``) — a placeholder cleanse that drops/keeps nothing. A
        transform that ALSO carries a meaningful rule (e.g. ``dedupe``, a cast/rename, a
        real-predicate filter) does real work and is NOT flagged.

    Pure, deterministic, conservative: only the EXACT synthesized scaffolds are caught; a
    user-refined op (a real predicate, a real check) is never a false positive."""
    if not isinstance(op, dict):
        return False
    kind = op.get("kind")
    op_id = op.get("id")
    desc = op.get("description")

    # Explicit needs_detail marker (id or U+26A0-prefixed description).
    if op_id in _NEEDS_DETAIL_IDS:
        return True
    if isinstance(desc, str) and desc.lstrip().startswith(_NEEDS_DETAIL_PREFIX):
        return True

    params = op.get("params") if isinstance(op.get("params"), dict) else {}

    if kind == "detect":
        checks = params.get("checks")
        if isinstance(checks, list) and checks:
            # Every check is a no-op predicate ⇒ the whole detect does nothing.
            return all(
                isinstance(c, dict) and is_noop_predicate(c.get("predicate"))
                for c in checks
            )
        return False

    if kind == "transform":
        rules = params.get("rules")
        if not isinstance(rules, list) or not rules:
            return False  # an empty/absent rule list is MISSING_OP_PARAM's concern, not no-op
        any_noop_filter = False
        for r in rules:
            if not isinstance(r, dict):
                return False  # a malformed rule is not the synthesized scaffold
            rtype = r.get("type")
            if rtype in _FILTER_RULE_TYPES:
                if is_noop_predicate(r.get("predicate")):
                    any_noop_filter = True
                    continue
                # a real-predicate filter is meaningful work
                return False
            # any non-filter rule (dedupe, cast, rename, derive, …) is meaningful work
            return False
        return any_noop_filter

    return False


def needs_refinement_issues(
    steps: list,
    *,
    spec_of: Callable[[dict], dict | None],
    make_issue: Callable[..., dict],
    code: str,
) -> list[dict]:
    """R-05: one BLOCKING ``NEEDS_REFINEMENT`` issue per unrefined no-op placeholder op.
    The activate/readiness gate refuses until the user refines it (or an explicit logged
    override is set).

    ``spec_of(step)`` extracts the step's skill_spec and ``make_issue(code, where, message)``
    builds an issue row — both passed in (like the session/column splits) so this module
    imports nothing from ``contract_validator`` (no import cycle)."""
    issues: list[dict] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        spec = spec_of(step)
        if not spec:
            continue
        for op in spec.get("operations") or []:
            if is_unrefined_noop_op(op):
                sid = step.get("id") or "<unknown>"
                oid = op.get("id") or op.get("kind") or "?"
                issues.append(make_issue(
                    code, f"step:{sid}:op:{oid}",
                    f"op {op.get('id') or op.get('kind')!r} is a synthesized no-op "
                    f"placeholder (predicate {op.get('params')}) the user has not refined; "
                    f"it would run as a no-op",
                ))
    return issues


def op_provenance(op: dict) -> dict[str, bool]:
    """PUBLIC (R-05 transparency / no-silent): per-op provenance the FE renders so the user
    ALWAYS sees what the LLM understood + what intake generated, and whether each op is a
    refined real op or a still-synthesized placeholder needing attention.

    Returns ``{"needs_refinement": bool, "synthesized": bool}`` — both True iff ``op`` is
    an unrefined synthesized no-op placeholder (the SAME predicate the activate gate blocks
    on, so the FE badge and the gate can never disagree). ``synthesized`` is an alias of
    the same signal today (the only synthesized-and-unrefined class we detect); kept as a
    distinct key so a future "synthesized-but-OK" distinction is a non-breaking addition.
    Pure; never raises."""
    needs = is_unrefined_noop_op(op) if isinstance(op, dict) else False
    return {"needs_refinement": needs, "synthesized": needs}


__all__ = [
    "is_noop_predicate",
    "is_unrefined_noop_op",
    "needs_refinement_issues",
    "op_provenance",
]
