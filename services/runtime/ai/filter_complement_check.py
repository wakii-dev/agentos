"""De Morgan complement-overlap guard — two ``keep_rows`` branches meant to PARTITION the
same data can never silently OVERLAP and double-count.

GENERIC tier (architecture-conformance §1): no use-case symbol, no per-case key. The
reported case (run_bf63bb34b08a4aa1 / wf_1d6960f34564 — a "valid/compute" filter built as
the negation of an "error/QC" filter but with OR instead of AND) is only a TEST of one
structural rule:

  When an analysis SPLITS one input into an error/QC ``keep_rows`` filter and a
  valid/compute ``keep_rows`` filter that is the element-wise NEGATION of it, the
  valid filter MUST be the true De Morgan complement. The complement of ``a OR b``
  is ``(NOT a) AND (NOT b)`` — so the negation filter must use ``match=all`` (AND).
  If BOTH use ``match=any`` (OR) they OVERLAP: a row satisfying exactly one bad
  condition (e.g. ``giá bán = 0`` with a non-null cost) sits in BOTH branches, so the
  error rows leak into the compute branch and the aggregate over-counts.

This module is the DETECTOR (D1) — deterministic, pure, no data, no I/O. It finds the
negated PAIR structurally (over a ``NEG_OP`` involution map), and reports only the true
OVERLAP combination (both ``keep_rows``, same input, element-wise negations, BOTH
``match=any``, each with ≥2 conditions). The cross-step guard (D2) is wired at the
contract gate (``contract_validator.contract_validate`` → ``spec_workflow``'s build-hard
gate → ``activate_flow`` GRAPH_INVALID), reachable on BOTH the intake and propose lanes.

CONSERVATIVE BY DESIGN — the risk is a false-block, so every narrowing is deliberate:
  * fires ONLY on a TRUE negated pair (a bijective element-wise op-negation, same
    column + value, order-insensitive) — two unrelated OR filters never match;
  * requires the pair to read the SAME resolved input producer — two negations over
    DIFFERENT inputs are not a partition of one dataset;
  * requires ≥2 conditions — a single-condition negation (``a`` vs ``not a``) is a
    PERFECT complement regardless of match mode, so it must never fire;
  * fires ONLY on the both-``match=any`` over-count case (the De Morgan dual A=all→B=any
    and the disjoint all/all case do NOT over-count, so they are not flagged).

Leaf module: imports the stdlib plus the stdlib-only executor composer
``operations/_conditions`` (for the ONE empty-cell rule). It does NOT import
``contract_validator`` / ``spec_workflow`` / ``activate_flow`` (which import THIS), so the
dependency edge is one-way + cycle-free — same shape as ``group_key_reconcile``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from services.runtime.operations._conditions import ORDERING_OPS, is_empty_cell_test

logger = logging.getLogger("agentos.runtime.ai.filter_complement_check")

#: Structural op negation — an INVOLUTION (``NEG_OP[NEG_OP[x]] == x``). Keyed on the
#: executor's structured-condition op vocabulary (``operations/_conditions.MULTI_COND_OPS``)
#: PLUS the symmetric spellings an analysis/extractor may emit (``in``/``not_in``,
#: ``is_null``/``not_null``). The null/0 sentinel values used by the reported case are
#: covered by ``==``↔``!=`` over the SAME value (``(col,'==','null')`` negates to
#: ``(col,'!=','null')``), so no value-level negation table is needed — GENERIC, not tied
#: to ``null``/``0`` literals.
NEG_OP: dict[str, str] = {
    "==": "!=",
    "!=": "==",
    ">": "<=",
    "<=": ">",
    ">=": "<",
    "<": ">=",
    "in": "not_in",
    "not_in": "in",
    "is_null": "not_null",
    "not_null": "is_null",
    "contains": "not_contains",
    "not_contains": "contains",
}

#: ``match`` spellings the executor (``operations/_conditions.compose_conditions``) treats
#: as OR. Anything else (incl. an ABSENT/empty match) is AND — mirrored EXACTLY so the
#: guard's notion of any/all equals the runtime's.
_OR_MATCH_TOKENS = frozenset({"any", "or", "bất kỳ", "bat ky"})

#: A ``${name}`` / ``${a.b}`` blackboard reference (mirrors ``contract_validator._REF`` — a
#: local copy keeps this a stdlib-only leaf with no import edge back to the validator).
_REF_RE = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}")

#: A row-affecting transform rule type (selects WHICH rows pass). Only a lone ``keep_rows``
#: is pairable; a ``drop_rows`` is the logical inverse (different semantics, out of scope)
#: and its presence makes an op a non-simple filter we do not pair.
_ROW_FILTER_RULE_TYPES = frozenset({"keep_rows", "drop_rows"})

#: Canonical value of an ``==``/``!=`` condition that tests "cell is empty" under the
#: executor's ONE empty-cell rule (``operations/_conditions.is_empty_cell_test``): absent /
#: ``None`` / ``""`` / ``''`` / ``'null'`` are the SAME condition there, so they must be the
#: same here. Distinct from every literal ``_canon_value`` can return, so a literal text
#: (e.g. ``'None'``) never pairs with an empty-cell test the executor treats differently.
_EMPTY_CELL = "\x00empty-cell"


def negate_op(op: Any) -> str | None:
    """The structural negation of a condition op, or ``None`` when the op has no clean
    negation in :data:`NEG_OP` (then the pair is NOT an unambiguous negation → no fire)."""
    return NEG_OP.get(str(op or "").strip().lower())


def match_is_any(match: Any) -> bool:
    """Whether a filter ``match`` mode is OR (any). Mirrors the executor: any/or/bất kỳ →
    OR; everything else (incl. absent) → AND. Pure."""
    return str(match or "").strip().lower() in _OR_MATCH_TOKENS


def _canon_value(value: Any) -> str:
    """Canonicalize a condition value so spelling variants of the SAME literal compare
    equal across the two filters (``0`` == ``0.0`` == ``"0"``; ``None`` == ``"null"`` ==
    ``"NULL"``). Deterministic; never raises."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        f = float(value)
        return str(int(f)) if f.is_integer() else repr(f)
    s = str(value).strip()
    low = s.casefold()
    # Only ``null`` is the engine's null literal (``quote_filter_value``); the texts
    # ``None``/``nan`` are compared as literal text by both executors (TD-1973), so they
    # must not pair with a null test here.
    if low == "null":
        return "null"
    if low in ("true", "false"):
        return low
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        f = float(s)
        return str(int(f)) if f.is_integer() else repr(f)
    return s


def _canon_condition(cond: Any) -> tuple[str, str, str] | None:
    """One structured condition ``{column, op, value}`` → a canonical
    ``(column, op, value)`` tuple, or ``None`` when it is not a usable structured
    condition (missing column/op). ``ci`` is intentionally NOT part of the identity: it is
    a no-op for comparator ops, and including it could only cause a false-NEGATIVE (a
    missed pair — the safe direction for a conservative detector), never a false-block."""
    if not isinstance(cond, dict):
        return None
    column = str(cond.get("column") or "").strip()
    op = str(cond.get("op") or "").strip().lower()
    if not column or not op:
        return None
    value = cond.get("value")
    if is_empty_cell_test(op, value):
        return (column, op, _EMPTY_CELL)
    if op in ORDERING_OPS and (value is None or not str(value).strip()):
        # Ordering comparator with no value = the đối-soát 0 in ``compose_one`` (one rule).
        return (column, op, "0")
    return (column, op, _canon_value(value))


def _condition_set(conditions: Any) -> frozenset[tuple[str, str, str]] | None:
    """A condition list → a canonical, order-insensitive SET of conditions, or ``None`` if
    the list is empty or ANY member is not a usable structured condition (a predicate-only
    or malformed filter cannot be reasoned about structurally → bail → no fire)."""
    if not isinstance(conditions, list) or not conditions:
        return None
    out: set[tuple[str, str, str]] = set()
    for cond in conditions:
        canon = _canon_condition(cond)
        if canon is None:
            return None
        out.add(canon)
    return frozenset(out)


def _negate_condition_set(
    cset: frozenset[tuple[str, str, str]],
) -> frozenset[tuple[str, str, str]] | None:
    """Element-wise negate a condition set (flip each op via :data:`NEG_OP`, keep column +
    value). Returns ``None`` if ANY op has no clean negation — then the pair is not an
    unambiguous structural negation and must NOT fire."""
    out: set[tuple[str, str, str]] = set()
    for column, op, value in cset:
        nop = NEG_OP.get(op)
        if nop is None:
            return None
        out.add((column, nop, value))
    return frozenset(out)


def is_negated_pair(a_conditions: Any, b_conditions: Any) -> bool:
    """Whether condition set B is the element-wise NEGATION of condition set A
    (order-insensitive, bijective on column+value with each op flipped via
    :data:`NEG_OP`). Pure; symmetric (NEG_OP is an involution). Returns ``False`` for a
    non-structured / malformed / unequal-cardinality / un-negatable pair."""
    a = _condition_set(a_conditions)
    b = _condition_set(b_conditions)
    if a is None or b is None or len(a) != len(b):
        return False
    negated_a = _negate_condition_set(a)
    return negated_a is not None and negated_a == b


# ── Filter-branch extraction from a built WorkflowDefinition's steps ──────────────


@dataclass(frozen=True)
class FilterBranch:
    """One pairable ``keep_rows`` filter branch found in a built step.

    ``input_key`` is the RESOLVED upstream producer identity (two branches reading the
    same data share it). ``conditions`` is kept RAW (the negation match canonicalizes it).
    """

    step_id: str
    op_id: str
    title: str
    input_key: str
    conditions: list[Any]
    match_any: bool
    num_conditions: int


def _ref_head(value: Any) -> str | None:
    """Head identifier of a ``${name}`` / ``${a.b}`` / bare ``name`` reference (the token
    before the first dot). ``None`` for a non-string / empty value."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    m = _REF_RE.fullmatch(s)
    token = m.group(1) if m else s
    return token.split(".", 1)[0] or None


def _embedded_ref_head(value: Any) -> str | None:
    """Head of the FIRST ``${...}`` reference embedded anywhere in a string (how a wired
    ``step.inputs`` value names its producer). ``None`` if there is no ``${...}``."""
    if isinstance(value, str):
        m = _REF_RE.search(value)
        if m:
            return m.group(1).split(".", 1)[0] or None
    return None


def _producer_identity(
    step: dict, spec: dict, op: dict, own_op_ids: set[str]
) -> str | None:
    """The RESOLVED upstream data identity a filter op reads — two filters reading the same
    producer share it. Deterministic + conservative: returns ``None`` (→ no pairing) when
    the input is ambiguous, so an exotic wiring can never cause a false-block.

    Resolution order:
      * ``op.input_ref`` head → if it is a DECLARED skill input, follow the step's wiring
        (``step.inputs[name]`` ``${producer}``) to the producer head (so two skills whose
        differently-named inputs are wired to the SAME producer still match); an unwired
        declared input falls back to its own name;
      * an ``input_ref`` head that is one of THIS skill's own op ids → an intra-skill
        intermediate, namespaced by step so it never collides with another skill's op id;
      * any other ``input_ref`` head → a direct producer/prior ref, used as-is;
      * NO ``input_ref`` → resolve via a SOLE declared input's wiring, else a SOLE
        ``depends_on``; otherwise ``None`` (ambiguous)."""
    step_inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
    declared = {
        i.get("name")
        for i in (spec.get("inputs") or [])
        if isinstance(i, dict) and i.get("name")
    }

    raw = op.get("input_ref")
    head: str | None = None
    if isinstance(raw, str):
        head = _ref_head(raw)
    elif isinstance(raw, list) and raw and isinstance(raw[0], str):
        head = _ref_head(raw[0])

    if head:
        if head in declared:
            producer = _embedded_ref_head(step_inputs.get(head))
            return producer or head
        if head in own_op_ids:
            return f"{step.get('id')}::{head}"
        return head

    if len(declared) == 1:
        only = next(iter(declared))
        return _embedded_ref_head(step_inputs.get(only)) or only
    deps = step.get("depends_on")
    if isinstance(deps, list) and len(deps) == 1 and deps[0]:
        return str(deps[0])
    return None


def _single_keep_rows_rule(op: dict, kind: str) -> dict | None:
    """The lone structured ``keep_rows`` rule of a filter op, or ``None`` when the op is not
    a SIMPLE single-keep_rows filter we can pair.

    Handles BOTH shapes:
      * the LOWERED ``transform`` op — ``params.rules`` must be EXACTLY one ``keep_rows``
        rule carrying a non-empty structured ``conditions`` list (a multi-rule or
        predicate-only op is not pairable — too composite to reason about);
      * the INTAKE-VERB ``filter`` op (defensive) — ``params.conditions`` + ``params.match``
        with a keep ``mode`` (a drop mode is the inverse, out of scope).

    Conservative: anything that is not an unambiguous single keep_rows-with-conditions
    returns ``None`` (no pairing)."""
    if kind not in ("transform", "filter"):
        return None
    params = op.get("params") if isinstance(op.get("params"), dict) else {}

    rules = params.get("rules")
    if isinstance(rules, list):
        # A simple filter op is exactly ONE row-filter rule; a multi-rule op (sequential
        # keep/drop, or keep + dedupe) is a composite we do not pair (avoid false reasoning).
        row_rules = [
            r
            for r in rules
            if isinstance(r, dict)
            and str(r.get("type") or "").strip().lower() in _ROW_FILTER_RULE_TYPES
        ]
        if len(rules) != 1 or len(row_rules) != 1:
            return None
        rule = row_rules[0]
        if str(rule.get("type") or "").strip().lower() != "keep_rows":
            return None
        if not isinstance(rule.get("conditions"), list) or not rule.get("conditions"):
            return None
        return rule

    # Intake-verb filter shape (no lowered rules): a keep-mode structured filter.
    if kind == "filter" and isinstance(params.get("conditions"), list) and params.get("conditions"):
        mode = str(params.get("mode") or "keep").strip().lower()
        if mode in ("drop", "remove", "xoa", "xóa"):
            return None
        return {"type": "keep_rows", "conditions": params["conditions"], "match": params.get("match")}
    return None


def _pairable_filters_in_step(step: Any) -> list[FilterBranch]:
    """Every pairable ``keep_rows`` filter branch in ONE built step (its skill_spec's ops).
    Pure; tolerant of malformed shapes (contributes nothing)."""
    if not isinstance(step, dict):
        return []
    spec = (step.get("config") or {}).get("skill_spec")
    if not isinstance(spec, dict):
        return []
    operations = spec.get("operations")
    if not isinstance(operations, list):
        return []
    own_op_ids = {
        o.get("id") for o in operations if isinstance(o, dict) and o.get("id")
    }
    title = str(step.get("title") or spec.get("name") or step.get("id") or "?")
    step_id = str(step.get("id") or "?")

    out: list[FilterBranch] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        kind = str(op.get("op") or op.get("kind") or "").strip().lower()
        rule = _single_keep_rows_rule(op, kind)
        if rule is None:
            continue
        cset = _condition_set(rule.get("conditions"))
        if cset is None:
            continue
        ident = _producer_identity(step, spec, op, own_op_ids)
        if ident is None:
            continue
        out.append(
            FilterBranch(
                step_id=step_id,
                op_id=str(op.get("id") or ""),
                title=title,
                input_key=ident,
                conditions=list(rule.get("conditions") or []),
                match_any=match_is_any(rule.get("match")),
                num_conditions=len(cset),
            )
        )
    return out


def find_complement_overlaps(steps: Any) -> list[dict[str, Any]]:
    """D1 + D2 detector — the De Morgan OVERLAP pairs across a built definition's steps.

    A pair ``(A, B)`` is reported ONLY when ALL hold (the over-count signature):
      * both are lone ``keep_rows`` filters reading the SAME resolved input producer;
      * B's conditions are the element-wise NEGATION of A's (``is_negated_pair``);
      * each has ≥2 conditions (a single-condition negation is a perfect complement —
        never an overlap);
      * BOTH use ``match=any`` (OR). The complement of an OR-filter must be AND; two
        OR negations OVERLAP and double-count. The dual (A=all → B=any) and the
        disjoint all/all case do NOT over-count and are NOT flagged.

    Returns a deterministic list of ``{"a": FilterBranch, "b": FilterBranch}`` (each
    unordered pair once). Pure; never raises."""
    if not isinstance(steps, list):
        return []
    branches: list[FilterBranch] = []
    for step in steps:
        branches.extend(_pairable_filters_in_step(step))

    by_input: dict[str, list[FilterBranch]] = {}
    for b in branches:
        by_input.setdefault(b.input_key, []).append(b)

    overlaps: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for group in by_input.values():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if not (a.match_any and b.match_any):
                    continue  # only the both-OR over-count case
                if a.num_conditions < 2 or b.num_conditions < 2:
                    continue  # single-condition negation is a perfect complement
                if not is_negated_pair(a.conditions, b.conditions):
                    continue
                key = tuple(sorted(((a.step_id, a.op_id), (b.step_id, b.op_id))))
                if key in seen:
                    continue
                seen.add(key)
                overlaps.append({"a": a, "b": b})
    return overlaps


# ── Humanized message + contract-gate wiring ─────────────────────────────────────

#: FRIENDLY Vietnamese line (no op-param names / ``${refs}`` / ``<op>.output`` / skill ids)
#: that NAMES the two overlapping steps so an accountant can locate + fix them. The
#: complement (valid/compute) branch must switch from "bất kỳ điều kiện" (OR) to "tất cả
#: điều kiện" (AND). Generic — independent of which branch is which (we cannot, and need
#: not, decide that structurally).
def humanize_overlap(title_a: str, title_b: str) -> str:
    return (
        f"Hai bước lọc “{title_a}” và “{title_b}” cùng đọc một nguồn dữ liệu và là phủ "
        f"định của nhau (ý định tách dữ liệu thành nhánh lỗi và nhánh hợp lệ), nhưng cả "
        f"hai đều dùng “bất kỳ điều kiện” (OR) nên chúng GIAO nhau — dòng lỗi sẽ lọt sang "
        f"nhánh hợp lệ và bị tính trùng vào kết quả. Bước giữ dòng hợp lệ (phần bù) cần "
        f"dùng “tất cả điều kiện” (AND), không phải “bất kỳ điều kiện”."
    )


def filter_complement_issues(steps: Any, *, make_issue: Any, code: str) -> list[dict]:
    """Cross-step contract issues for the De Morgan overlap (D2), one per detected pair.

    ``make_issue`` is the contract validator's issue factory (``contract_validator._issue``)
    so the row carries the SAME ``{code, severity, where, message, detail}`` shape as every
    other gate issue. The friendly ``message`` is OVERRIDDEN with the dynamic, step-named
    line (the standard factory only knows the static per-code line); ``detail`` keeps the
    technical English for logs/devs. Pure; never raises."""
    issues: list[dict] = []
    for overlap in find_complement_overlaps(steps):
        a: FilterBranch = overlap["a"]
        b: FilterBranch = overlap["b"]
        detail = (
            f"complementary-filter overlap: keep_rows filters {a.op_id!r} (step "
            f"{a.step_id!r}) and {b.op_id!r} (step {b.step_id!r}) read the same input "
            f"{a.input_key!r} and are element-wise negations, but BOTH use match=any (OR). "
            f"By De Morgan the complement of an OR-filter must use match=all (AND); two "
            f"match=any negated filters OVERLAP, so error/QC rows leak into the "
            f"valid/compute branch and are double-counted. Set the complement "
            f"(valid/compute) filter's match to 'all'."
        )
        row = make_issue(code, f"step:{b.step_id}", detail)
        # Dynamic friendly message (titles can't flow through the static per-code humanizer).
        if isinstance(row, dict):
            row["message"] = humanize_overlap(a.title, b.title)
        issues.append(row)
        logger.warning(
            "filter_complement_check: De Morgan OVERLAP — keep_rows %r (step %r) and %r "
            "(step %r) over input %r are negated but both match=any; error rows would leak "
            "into the compute branch (fail-loud at activate)",
            a.op_id, a.step_id, b.op_id, b.step_id, a.input_key,
        )
    return issues


__all__ = [
    "NEG_OP",
    "negate_op",
    "match_is_any",
    "is_negated_pair",
    "FilterBranch",
    "find_complement_overlaps",
    "humanize_overlap",
    "filter_complement_issues",
]
