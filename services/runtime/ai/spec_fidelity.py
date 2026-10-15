"""Detailed-op fidelity carry for a synthesized skill_spec chain (PROD FIX —
golden_e2e silent-green regression).

Background — why this exists
----------------------------
Commit 8d89a19 routed transform/upload/mapping skills through
``operation_synthesizer.synthesize_operations`` (the right call: assigning the
WHOLE-team ``analysis.detailed_operations`` chain to a SINGLE scoped skill both
mis-scopes it AND fails ``operation_kinds`` validation — its free-form
``params_sketch`` carries a fetch source as a human label, a merge key as a string,
a report format ``"Excel (.xlsx)"``, a cast rule without ``to_type``, an ``apply_to``
key, etc. — so those skills previously got NO spec, the "Tạo lại đặc tả" silent
no-op). But the synthesized GENERIC chain DROPS the fidelity those skills' OWN
detailed ops carry — the merge ``expected_parts``/``on_missing_part``/``dedupe_key``
and the transform drop-row predicate / ``cast`` ``to_type`` — so a dirty input is
silent-greened (``test_golden_e2e`` cases a_merge_six_dedupe_clean /
g_assembler_transform / h_assembler_inferred_schema report PASS on data the suite
exists to catch).

What this does (approved direction A)
-------------------------------------
``carry_detailed_fidelity`` restores the fidelity WITHOUT re-breaking scoping: it
KEEPS the synthesized chain's single-source-scoped SHAPE and only overlays the
SCHEMA-VALID fidelity params from the skill's matching detailed ops — the first
detailed ``merge`` onto the synthesized merge op, and the detailed ``transform``
rules onto the synthesized transform sub-chain. Anything non-canonical (the free-form
analyzer sketch that fails ``operation_kinds``) is dropped by the canonical
extractors, and the enriched chain is RE-VALIDATED: a chain that would not validate
is discarded in favour of the safe synthesized one, so a scoped skill's spec can
never regress to *rejected* (the bug 8d89a19 fixed). Pure + deterministic; no I/O.
"""

from __future__ import annotations

import copy
from typing import Any

from services.runtime.specs.validator import validate_skill_spec

# Enum/shape vocabularies mirrored from operation_kinds.schema.json so the overlay
# can only ever ADD params that keep params_merge / params_transform valid.
_VALID_ON_MISSING = frozenset({"fail", "warn", "ignore"})
_VALID_DEDUPE_STRATEGY = frozenset({"keep_first", "keep_last", "none"})
_VALID_JOIN_HOW = frozenset({"inner", "left", "right", "outer"})
_VALID_RULE_TYPES = frozenset(
    {"drop_rows", "keep_rows", "rename", "cast", "derive", "fill", "dedupe", "normalize"}
)


def _str_keys(value: Any) -> list[str]:
    """Non-empty string members of a list (a ``dedupe_key`` / ``join_key`` array)."""
    if not isinstance(value, list):
        return []
    return [k for k in value if isinstance(k, str) and k]


def _canonical_merge_fidelity(sketch: dict) -> dict:
    """Schema-valid ``merge`` params to overlay onto a synthesized merge op.

    Ports ONLY keys that keep ``params_merge`` valid: ``expected_parts`` (int ≥ 1),
    ``on_missing_part`` / ``dedupe_strategy`` / ``join_how`` within their enums,
    ``dedupe_key`` as a non-empty string array. ``mode=join`` is carried only WITH a
    ``join_key`` (the schema requires it). A free-form sketch value (a label, a wrong
    enum) is simply not carried — so the overlay can never invalidate the op.
    """
    out: dict[str, Any] = {}
    if not isinstance(sketch, dict):
        return out
    ep = sketch.get("expected_parts")
    if isinstance(ep, int) and not isinstance(ep, bool) and ep >= 1:
        out["expected_parts"] = ep
    if sketch.get("on_missing_part") in _VALID_ON_MISSING:
        out["on_missing_part"] = sketch["on_missing_part"]
    dedupe_key = _str_keys(sketch.get("dedupe_key"))
    if dedupe_key:
        out["dedupe_key"] = dedupe_key
    if sketch.get("dedupe_strategy") in _VALID_DEDUPE_STRATEGY:
        out["dedupe_strategy"] = sketch["dedupe_strategy"]
    mode = sketch.get("mode")
    join_key = _str_keys(sketch.get("join_key"))
    if mode == "concat":
        out["mode"] = "concat"
    elif mode == "join" and join_key:
        out["mode"] = "join"
        out["join_key"] = join_key
        if sketch.get("join_how") in _VALID_JOIN_HOW:
            out["join_how"] = sketch["join_how"]
    return out


def _is_canonical_rule(rule: Any) -> bool:
    """True when a transform rule is canonical per
    ``operation_kinds.schema.json#/$defs/transformRule`` (so overlaying it can never
    make ``params_transform`` invalid). The analyzer's free-form rules — a ``cast``
    missing ``to_type`` (it writes ``to``), a ``rename`` with no ``map`` — are
    rejected here and dropped from the carry.
    """
    if not isinstance(rule, dict):
        return False
    t = rule.get("type")
    if t not in _VALID_RULE_TYPES:
        return False
    if t in ("drop_rows", "keep_rows"):
        return isinstance(rule.get("predicate"), str) and bool(rule.get("predicate"))
    if t == "rename":
        m = rule.get("map")
        return (isinstance(m, dict) and bool(m)
                and all(isinstance(v, str) and v for v in m.values()))
    if t == "cast":
        return (isinstance(rule.get("field"), str) and bool(rule.get("field"))
                and isinstance(rule.get("to_type"), str) and bool(rule.get("to_type")))
    if t == "derive":
        return bool(rule.get("field")) and bool(rule.get("value"))
    if t == "fill":
        return bool(rule.get("field"))
    if t == "normalize":
        return (bool(rule.get("field"))
                and isinstance(rule.get("ops"), list) and bool(rule.get("ops")))
    return t == "dedupe"  # dedupe needs only `type` (key/strategy are optional extras)


def _canonical_transform_rules(detailed: list[dict]) -> list[dict]:
    """All canonical transform rules across the skill's detailed transform ops, in
    order — the fidelity (drop-row predicates, ``cast`` ``to_type``, ``rename`` map,
    ``dedupe`` key) to overlay onto the synthesized transform sub-chain.
    """
    rules: list[dict] = []
    for dop in detailed:
        if not isinstance(dop, dict) or dop.get("kind") != "transform":
            continue
        for rule in (dop.get("params_sketch") or {}).get("rules") or []:
            if _is_canonical_rule(rule):
                rules.append(rule)
    return rules


def _probe_valid(ops: list[dict], inputs: list[dict], outputs: list[dict]) -> bool:
    """Validate a candidate op chain via a throwaway probe spec (same gate the
    synthesizer uses) — fail-closed: an empty/invalid chain is never accepted."""
    spec = {
        "skill_id": "probe", "name": "probe", "skill_type": "transform", "version": 1,
        "inputs": inputs or [{"name": "input", "type": "table"}],
        "outputs": outputs or [{"name": "out", "type": "table"}],
        "operations": ops,
    }
    return bool(ops) and validate_skill_spec(spec).ok


def carry_detailed_fidelity(ops: list[dict], detailed: list[dict],
                            inputs: list[dict], outputs: list[dict]) -> list[dict]:
    """Overlay a skill's OWN detailed-op fidelity onto its SYNTHESIZED scoped chain.

    Overlays the first detailed ``merge``'s canonical params onto the synthesized
    merge op, and replaces the synthesized transform sub-chain (the generic
    clean+normalize pair) with ONE transform op carrying the detailed transform rules
    — preserving the chain's scoping (same ``input_ref`` / merge slot). Non-canonical
    sketches contribute nothing, and the enriched chain is re-validated: a chain that
    would not validate is discarded in favour of the safe synthesized one. Returns a
    NEW list when enriched, else the original ``ops``.
    """
    if not detailed:
        return ops
    merge_fidelity: dict = {}
    for dop in detailed:
        if isinstance(dop, dict) and dop.get("kind") == "merge":
            merge_fidelity = _canonical_merge_fidelity(dop.get("params_sketch") or {})
            break
    transform_rules = _canonical_transform_rules(detailed)
    if not merge_fidelity and not transform_rules:
        return ops  # nothing canonical to carry — keep the synthesized chain

    enriched: list[dict] = []
    transform_applied = False
    for op in ops:
        kind = op.get("kind")
        if kind == "merge" and merge_fidelity:
            new_op = dict(op)
            new_op["params"] = {**(op.get("params") or {}), **merge_fidelity}
            enriched.append(new_op)
        elif kind == "transform" and transform_rules:
            # Collapse the synthesized clean+normalize transform pair into the single
            # fidelity-carrying transform; drop the trailing synth transform op(s)
            # (they are terminal in the synth chain, so nothing references them).
            if transform_applied:
                continue
            new_op = dict(op)
            new_op["params"] = {"rules": copy.deepcopy(transform_rules)}
            enriched.append(new_op)
            transform_applied = True
        else:
            enriched.append(op)

    if enriched == ops:
        return ops
    # Never ship an invalid chain: if the overlay broke validity (a non-canonical
    # sketch slipped through), keep the synthesized scaffold the scoped skill relies on.
    return enriched if _probe_valid(enriched, inputs, outputs) else ops


__all__ = ["carry_detailed_fidelity"]
