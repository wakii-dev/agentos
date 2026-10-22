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

from ._op_grounding import RULE_REQUIREMENTS, rule_evidence
from ._rule_compilers import COMPILERS, TRANSFORM, compile_item
from ._synth_params import synthesize_op_params

#: Kinds whose synthesizer falls back to a scaffold that DOES something (``detect``'s
#: scaffold is a no-op the activate gate already refuses — ``_contract_noop``).
SCAFFOLD_KINDS: frozenset[str] = frozenset({"transform", "aggregate"})
REASON_NOT_EXECUTABLE = "rule_not_executable"


def _counts(ev: Mapping[str, Any]) -> bool:
    """``rule_evidence``'s own test of an item that says something (kept in step with it)."""
    return bool(ev["columns"] or ev["operator"] or ev["values"]
                or ev["type"] in RULE_REQUIREMENTS)


def rule_items(op: Mapping[str, Any]) -> list[tuple[Mapping[str, Any], dict[str, Any]]]:
    """``[(raw item, normalised evidence)]`` of ``op``'s rule. The evidence is the grounding
    gate's own reading (``rule_evidence`` — one normaliser for both); the raw item carries
    the structured parts the evidence object has no field for (``group_by``, ``function``,
    ``as``, ``normalizers``). When the two cannot be paired item for item, the raw side is
    empty — a compiler then lacks those parts and the rule is asked, never guessed."""
    evidence = rule_evidence(op)
    rule = op.get("rule")
    if isinstance(rule, Mapping):
        raws: list[Mapping[str, Any]] = [rule]
    else:
        sketch = op.get("params_sketch")
        raws = []
        if isinstance(sketch, Mapping):
            raws = [x for k in ("rules", "checks") for x in (sketch.get(k) or [])
                    if isinstance(x, Mapping)] or [sketch]
        raws = [r for r in raws if _counts(rule_evidence({"kind": op.get("kind"), "rule": r})[0])]
    if len(raws) != len(evidence):
        raws = [{} for _ in evidence]
    return list(zip(raws, evidence))


def compile_rule(kind: str, op: Mapping[str, Any] | None,
                 header: list[str]) -> tuple[str, dict[str, Any]] | None:
    """``(executor kind, params)`` compiled from ``op``'s structured rule, or ``None``.

    Every evidence item must compile. Row / column rules (``transform``) chain in one
    ``transform`` op; an ``aggregate`` / ``derive`` rule is an op of its own and compiles
    only as the op's single item (two reshapes in one analysis op cannot be ordered from
    the rule alone)."""
    k = str(kind or "").strip().lower()
    if k not in SCAFFOLD_KINDS or not isinstance(op, Mapping):
        return None
    items = rule_items(op)
    compiled = [compile_item(raw, ev, list(header or [])) for raw, ev in items]
    if not compiled or any(c is None for c in compiled):
        return None
    if all(c[0] == TRANSFORM for c in compiled):
        return TRANSFORM, {"rules": [r for _, rules in compiled for r in rules]}
    if len(compiled) == 1:
        own_kind, params = compiled[0]
        return own_kind, params
    return None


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
           "is_uncompiled", "nth_of_kind", "rule_items", "rule_params", "unbuilt_question"]
