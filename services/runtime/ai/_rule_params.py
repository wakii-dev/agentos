"""A rule step is composed only with run-time params compiled from the person's rule, else it
is ASKED (review PA P1 — "a rule op with no executable params is synthesized as drop-nothing
+ dedupe"; golden round 2 F2 — "the compiler covers filter / dedupe / rename only").

Harness mapping (rules §0): **Context** (the run-time params come from the analysis op's
structured ``rule`` — columns / operator / values the grounding gate already proved against
the person's words and the sample header) + **Validation** (fail toward the person, never
toward a run). ``_synth_params.synthesize_op_params`` cannot read an op's rule: for
``transform`` / ``aggregate`` it returns a generic SCAFFOLD (``drop_rows expr: False`` +
``dedupe``; ``group_by id`` / ``sum amount``). Composed, that step runs work nobody asked for,
and the contract gate cannot tell it from a refined op (``dedupe`` is real work). So the ONE
rule, used by both places that turn an analysis op into a skill (the main chain
``team_compose`` and a stream's preparation chain ``_compose_sources``):

1. :func:`compile_rule` compiles every rule type of the analyzer schema the executors run
   exactly (``_rule_compilers``) into ``(executor kind, params)``: ``filter`` / ``dedupe`` /
   ``rename`` / ``normalize`` / ``drop_empty`` → ``transform`` rules; ``aggregate`` → the
   ``aggregate`` op; ``derive`` → the ``derive_column`` op. A rule missing a part the
   executor needs (no direction, no group-by, no function, no normalizer, an expression
   written only as prose…), a ``sort`` (no executor) or a ``flag`` (a ``detect`` check, not a
   transform) is NOT compiled. :func:`rule_params` is the params-only view for a caller
   that keeps the analysis kind: it answers only when the compiled kind IS that kind;
2. otherwise the shared synthesizer runs, and :func:`is_uncompiled` (params == the kind's
   scaffold) leaves the step out and :func:`unbuilt_question` asks for what is missing.

Pure + deterministic, no I/O; nothing here is specific to a business process.
"""
from __future__ import annotations

from typing import Any, Mapping

from ._op_grounding import fold
from ._rule_compilers import AGGREGATE, COMPILERS, TRANSFORM, compile_item
from ._rule_evidence import rule_entries
from ._synth_params import synthesize_op_params

#: Kinds whose synthesizer falls back to a scaffold that DOES something (``detect``'s
#: scaffold is a no-op the activate gate already refuses — ``_contract_noop``).
SCAFFOLD_KINDS: frozenset[str] = frozenset({"transform", "aggregate"})
REASON_NOT_EXECUTABLE = "rule_not_executable"


def rule_items(op: Mapping[str, Any]) -> list[tuple[Mapping[str, Any], dict[str, Any]]]:
    """``[(raw item, normalised evidence)]`` of ``op``'s rule — the rule evidence reader's own
    pairing (``_rule_evidence.rule_entries``: one normaliser for the grounding gate and the
    compiler, sketch-level reshape parts already inherited by each item)."""
    return rule_entries(op)


def _one_aggregate(compiled: list[tuple[str, Any]]) -> dict[str, Any] | None:
    """Aggregate items of ONE rule that group by the same columns (the model often writes
    one item per measure) → ONE ``aggregate`` op with every measure, in item order. Items
    grouping by different columns are two reshapes whose order the rule does not state ⇒
    ``None`` (asked), never merged. Output names must stay distinct (the executor refuses a
    collision; it is asked here first)."""
    groups = {frozenset(fold(g) for g in params["group_by"]) for _, params in compiled}
    if len(groups) != 1:
        return None
    group = compiled[0][1]["group_by"]
    aggregations = [a for _, params in compiled for a in params["aggregations"]]
    names = [fold(a["as"]) for a in aggregations]
    if len(set(names)) != len(names) or set(names) & {fold(g) for g in group}:
        return None
    return {"group_by": list(group), "aggregations": aggregations}


def compile_rule(kind: str, op: Mapping[str, Any] | None,
                 header: list[str]) -> tuple[str, dict[str, Any]] | None:
    """``(executor kind, params)`` compiled from ``op``'s structured rule, or ``None``.

    Every evidence item must compile. Row / column rules (``transform``) chain in one
    ``transform`` op; ``aggregate`` items sharing one group-by are ONE aggregate op with
    several measures (:func:`_one_aggregate`); any other reshape (``derive``, aggregates over
    different group-bys, a reshape mixed with row rules) compiles only as the op's single
    item (two reshapes in one analysis op cannot be ordered from the rule alone)."""
    k = str(kind or "").strip().lower()
    if k not in SCAFFOLD_KINDS or not isinstance(op, Mapping):
        return None
    items = rule_items(op)
    compiled = [compile_item(raw, ev, list(header or [])) for raw, ev in items]
    if not compiled or any(c is None for c in compiled):
        return None
    if all(c[0] == TRANSFORM for c in compiled):
        return TRANSFORM, {"rules": [r for _, rules in compiled for r in rules]}
    if all(c[0] == AGGREGATE for c in compiled):
        merged = _one_aggregate(compiled)
        return (AGGREGATE, merged) if merged is not None else None
    if len(compiled) == 1:
        own_kind, params = compiled[0]
        return own_kind, params
    return None


def merged_aggregate(op: Mapping[str, Any]) -> dict[str, Any] | None:
    """The ONE ``aggregate`` op ``op``'s rule compiles to with the names as written (no
    header), else ``None`` — the canonical shape of an aggregate whatever the item layout
    (one item per measure, measures in one item, a sketch-level group-by): the consensus
    vote reads it, so equivalent answers agree (:func:`_one_aggregate`, one merge)."""
    compiled = compile_rule(str(op.get("kind") or ""), op, [])
    return compiled[1] if compiled is not None and compiled[0] == AGGREGATE else None


def rule_params(kind: str, op: Mapping[str, Any] | None, header: list[str]) -> dict | None:
    """Run-time params compiled from ``op``'s structured rule when they run under ``kind``
    (the caller's op kind), or ``None`` (the caller then synthesizes, and
    :func:`is_uncompiled` decides). A rule that compiles to another executor kind (a
    ``transform`` op whose rule is an aggregate) is ``None`` here — a caller that can
    re-kind the op reads :func:`compile_rule`."""
    compiled = compile_rule(kind, op, header)
    k = str(kind or "").strip().lower()
    return compiled[1] if compiled is not None and compiled[0] == k else None


def is_uncompiled(kind: str, params: Any) -> bool:
    """True when ``params`` are the kind's generic scaffold — nothing of the op compiled."""
    k = str(kind or "").strip().lower()
    return k in SCAFFOLD_KINDS and params == synthesize_op_params(k)


def unbuilt_question(kind: str, description: str, op_index: int | None) -> dict[str, Any]:
    """The ``rule_questions`` card of a step that was not composed."""
    rule = " ".join(str(description or "").split())[:300]
    return {"op_index": op_index, "kind": str(kind or "").strip().lower(),
            "reason": REASON_NOT_EXECUTABLE, "rule": rule,
            "question": (f"Bước “{rule or kind}” chưa dựng được vì chưa rõ làm trên cột nào, "
                         "với điều kiện gì. Anh/chị nói rõ cột và điều kiện (ví dụ: chỉ giữ "
                         "các dòng có Trạng thái khác Hủy) để hệ thống dựng bước này.")[:300]}


def nth_of_kind(ops: Any, kind: str, n: int) -> tuple[int | None, dict]:
    """``(index, op)`` of the ``n``-th op of ``kind`` in ``ops`` (chain normalisation keeps
    same-kind ops in analysis order), else ``(None, {})``."""
    seen = 0
    for i, op in enumerate(ops or []):
        if isinstance(op, dict) and str(op.get("kind") or "").strip().lower() == kind:
            if seen == n:
                return i, op
            seen += 1
    return None, {}


def index_of(ops: Any, kind: str, rule: str) -> int | None:
    """Index in the analysis ``detailed_operations`` of the first op of ``kind`` worded
    ``rule`` (one numbering base for every question card, review CMP-18)."""
    for i, op in enumerate(ops or []):
        if isinstance(op, dict) and str(op.get("kind") or "").strip().lower() == kind \
                and " ".join(str(op.get("description") or "").split())[:300] == rule:
            return i
    return None


__all__ = ["COMPILERS", "REASON_NOT_EXECUTABLE", "SCAFFOLD_KINDS", "compile_rule", "index_of",
           "is_uncompiled", "merged_aggregate", "nth_of_kind", "rule_items", "rule_params",
           "unbuilt_question"]
