"""A rule step is composed only with run-time params compiled from the person's rule, else it
is ASKED (review PA P1 — "a rule op with no executable params is synthesized as drop-nothing
+ dedupe").

Harness mapping (rules §0): **Context** (the run-time params come from the analysis op's
structured ``rule`` — columns / operator / values the grounding gate already proved against
the person's words and the sample header) + **Validation** (fail toward the person, never
toward a run). ``_synth_params.synthesize_op_params`` cannot read an op's rule: for
``transform`` / ``aggregate`` it returns a generic SCAFFOLD (``drop_rows expr: False`` +
``dedupe``; ``group_by id`` / ``sum amount``). Composed, that step runs work nobody asked for,
and the contract gate cannot tell it from a refined op (``dedupe`` is real work). So the ONE
rule, used by both places that turn an analysis op into a skill (the main chain
``team_compose`` and a stream's preparation chain ``_compose_sources``):

1. :func:`rule_params` compiles the rule kinds the executor runs exactly — a ``filter``
   whose direction is stated (``keep``: keep / remove the rows whose column compares to
   literal values, ``keep_rows`` / ``drop_rows`` structured ``conditions``), a ``dedupe`` (on the named columns, or whole rows) and a ``rename``
   (each named column → the new name written for it);
2. otherwise the shared synthesizer runs, and :func:`is_uncompiled` (params == the kind's
   scaffold) leaves the step out and :func:`unbuilt_question` asks for what is missing.

Pure + deterministic, no I/O; nothing here is specific to a business process.
"""
from __future__ import annotations

from typing import Any, Mapping

from ._op_grounding import RUN_DATE, fold, rule_evidence
from ._synth_params import synthesize_op_params

#: Kinds whose synthesizer falls back to a scaffold that DOES something (``detect``'s
#: scaffold is a no-op the activate gate already refuses — ``_contract_noop``).
SCAFFOLD_KINDS: frozenset[str] = frozenset({"transform", "aggregate"})
REASON_NOT_EXECUTABLE = "rule_not_executable"
#: Rule operators → the executor's structured-condition comparators
#: (``operations/_conditions.MULTI_COND_OPS``). Others (``in`` / ``not_in`` / unary) are asked.
_COMPARATORS = {"eq": "==", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=",
                "contains": "contains", "not_contains": "not_contains"}


def _resolve(columns: list[str], header: list[str]) -> list[str]:
    """The header spelling of every named column; a column the header lacks keeps the
    person's spelling (the grounding gate proved it from their words; the executor fails
    loud on an absent column — never a silent no-op)."""
    by_fold = {fold(c): c for c in header or [] if fold(c)}
    return [str(by_fold.get(fold(c), c)) for c in columns]


def _filter(ev: Mapping[str, Any], header: list[str]) -> dict | None:
    """``keep_rows`` / ``drop_rows`` for "column <op> literal(s)", by the rule's stated
    direction (``keep``: true = keep the matching rows, false = remove them). A rule with no
    stated direction is not compiled — "bỏ dòng huỷ" can be written as a condition on the
    rows to keep OR to remove, and guessing would invert the result silently (review Pass 2
    REV2-2). A value that is a column name or the run date (a column-vs-column / date
    comparison) is not compiled here either — both are asked."""
    if not isinstance(ev.get("keep"), bool):
        return None
    columns = _resolve(list(ev["columns"]), header)
    values = [str(v).strip() for v in ev["values"]]
    if not columns or len(columns) != 1 or not values or any(
            not v or v == RUN_DATE or fold(v) in {fold(c) for c in header} for v in values):
        return None
    op = ev["operator"]
    if op == "between" and len(values) == 2:
        conds = [{"column": columns[0], "op": ">=", "value": values[0]},
                 {"column": columns[0], "op": "<=", "value": values[1]}]
    elif op in _COMPARATORS and len(values) == 1:
        conds = [{"column": columns[0], "op": _COMPARATORS[op], "value": values[0]}]
    else:
        return None
    return {"type": "keep_rows" if ev["keep"] else "drop_rows", "conditions": conds,
            "match": "all"}


def _dedupe(ev: Mapping[str, Any], header: list[str]) -> dict | None:
    if not ev["columns"]:
        return {"type": "dedupe"}                      # whole identical rows
    return {"type": "dedupe", "key": _resolve(list(ev["columns"]), header)}


def _rename(ev: Mapping[str, Any], header: list[str]) -> dict | None:
    """``rename`` column(s) → the new name(s) the person wrote, one value per column."""
    columns, values = list(ev["columns"]), [str(v).strip() for v in ev["values"]]
    if not columns or len(columns) != len(values) or not all(values):
        return None
    return {"type": "rename", "map": dict(zip(_resolve(columns, header), values))}


_COMPILERS = {"filter": _filter, "dedupe": _dedupe, "rename": _rename}


def rule_params(kind: str, op: Mapping[str, Any] | None, header: list[str]) -> dict | None:
    """Run-time params compiled from ``op``'s structured rule, or ``None`` (the caller then
    synthesizes, and :func:`is_uncompiled` decides). Every evidence item must compile."""
    if str(kind or "").strip().lower() != "transform" or not isinstance(op, Mapping):
        return None
    rules = []
    for ev in rule_evidence(op):
        compiler = _COMPILERS.get(ev["type"])
        rule = compiler(ev, list(header or [])) if compiler else None
        if rule is None:
            return None
        rules.append(rule)
    return {"rules": rules} if rules else None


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


__all__ = ["REASON_NOT_EXECUTABLE", "SCAFFOLD_KINDS", "index_of", "is_uncompiled", "nth_of_kind",
           "rule_params", "unbuilt_question"]
