"""Deterministic business-correctness checks of the Process IR (spec teach-compose-v2 R-7,
D-8). Each violation is a QUESTION on its step (the step compiles ``pending``,
``business_check_failed`` / ``column_missing`` / ``rule_not_expressible``) — never an
automatic fix: the person confirms what they meant.

Harness mapping (rules §0): **Validation**. The three MEAS5 correctness errors the structural
golden could not score are each one rule here, generic over any process:

* **(a) reconcile key** — every column the person named after "theo …" ("by …") in the
  reconcile sentence ("theo ký hiệu + số hoá đơn") must be covered by ``reconcile.keys``;
  every key must exist on both sides (stream columns); the key value kinds on the sample
  must be comparable (number vs text).
* **(b) tolerance** — the amount quoted in the reconcile sentence (deterministic reader:
  Vietnamese/English thousands grouping + a currency / magnitude unit) must equal
  ``reconcile.tolerance``; a tolerance nobody stated, or a percentage (the executor
  tolerance is an absolute amount), is a question.
* **(c) join vs concat** — a ``merge_concat`` whose sentence says "theo <column>" and that
  column exists in every input is a join the person asked for.
* **(d) normalizers** — a quoted normalizer must be in the executor tables
  (``enums.transform_normalizer`` for the Rule IR, ``enums.KEY_NORMALIZERS`` for keys);
  a join on the sample must not be many-to-many.

Text matching is structural (the "theo" preposition, the amount grammar) over the folded
form of ``_op_grounding.fold``; no use-case words. Pure, no LLM.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Mapping, Sequence

from .._op_grounding import fold
from .enums import KEY_NORMALIZERS, PendingReason, transform_normalizer
from .validate import IrIssue, evidence_sentences, nfc, question, stream_columns

#: "theo <columns>" / "by <columns>" up to the end of the clause (a digit-free comma, a
#: semicolon / colon or the end) — the columns a step is keyed on.
_BY_RE = re.compile(r"\b(?:theo|by)\s+(?P<cols>.+?)(?=(?<!\d),(?!\d)|[;:]|$)",
                    re.IGNORECASE)
_KEY_SPLIT_RE = re.compile(r"\s*(?:\+|&|/|,|\bvà\b|\bcùng\b|\band\b)\s*", re.IGNORECASE)
#: An amount with a unit: ``1.000đ`` · ``1,5 triệu`` · ``500k`` · ``2%`` · ``1000 VND``.
_AMOUNT_RE = re.compile(
    r"(?<![\w.,])(?P<num>\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>%|k\b|nghìn\b|ngàn\b|tr\b|triệu\b|tỷ\b|đồng\b|đ\b|vnđ\b|vnd\b)",
    re.IGNORECASE)
_SCALE = {"k": 1e3, "nghìn": 1e3, "ngàn": 1e3, "tr": 1e6, "triệu": 1e6, "tỷ": 1e9}


def read_amounts(text: str) -> list[tuple[float, bool]]:
    """Every ``(value, is_percent)`` written with a unit in ``text``, in order."""
    out = []
    for m in _AMOUNT_RE.finditer(nfc(text)):
        num, unit = m.group("num"), m.group("unit").lower()
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num) and len(set(re.findall(r"[.,]", num))) == 1:
            value = float(re.sub(r"[.,]", "", num))
        else:
            value = float(num.replace(",", "."))
        out.append((value * _SCALE.get(unit, 1.0), unit == "%"))
    return out


def _tokens(text: Any) -> set[str]:
    return set(fold(text).split())


def _mentions(sentences: Iterable[str]) -> list[str]:
    """The column mentions after "theo"/"by" in ``sentences``."""
    out: list[str] = []
    for s in sentences:
        for m in _BY_RE.finditer(nfc(s)):
            out += [p.strip() for p in _KEY_SPLIT_RE.split(m.group("cols")) if p.strip()]
    return out


def _names(mention: str, columns: Iterable[str]) -> list[str]:
    """Columns ``mention`` names: one's words contain the other's (folded)."""
    mt = _tokens(mention)
    return [c for c in columns if mt and (ct := _tokens(c)) and (mt <= ct or ct <= mt)]


def _frame(element_id: str, ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]],
           frames: Mapping[str, Mapping[str, Any]] | None) -> Mapping[str, Any] | None:
    """Rows of an element: a dry-run frame when given, else a source's sample file."""
    if frames and element_id in frames:
        return frames[element_id]
    for src in ir.get("sources") or []:
        if isinstance(src, Mapping) and src.get("id") == element_id:
            name = nfc(src.get("sample_file")).casefold()
            for s in samples:
                if isinstance(s, Mapping) and nfc(s.get("file")).casefold() == name:
                    return s
    return None


def _column_values(frame: Mapping[str, Any] | None, column: str) -> list[Any] | None:
    if not frame:
        return None
    cols = [nfc(c) for c in frame.get("columns") or []]
    if nfc(column) not in cols:
        return None
    i = cols.index(nfc(column))
    return [r[i] for r in frame.get("rows") or [] if isinstance(r, (list, tuple)) and i < len(r)
            and r[i] not in (None, "")]


def _kind(values: Sequence[Any]) -> str | None:
    def numeric(v: Any) -> bool:
        if isinstance(v, bool):
            return False
        if isinstance(v, (int, float)):
            return True
        return bool(re.fullmatch(r"\s*-?\d+(?:[.,]\d+)?\s*", str(v)))
    if not values:
        return None
    flags = {numeric(v) for v in values}
    return None if len(flags) > 1 else ("number" if flags.pop() else "text")


# ── checks ───────────────────────────────────────────────────────────────────────────

def _reconcile_issues(step: Mapping[str, Any], ir: Mapping[str, Any], turns: Sequence[str],
                      cols: Mapping[str, list[str] | None], samples, frames) -> list[IrIssue]:
    sid, spec = step.get("id", ""), step.get("reconcile")
    if not isinstance(spec, Mapping):
        return []
    keys = [nfc(k) for k in spec.get("keys") or []]
    inputs = list(step.get("inputs") or [])
    sides = [cols.get(i) for i in inputs]
    issues: list[IrIssue] = []
    for side, have in zip(inputs, sides):
        missing = [k for k in keys if have is not None and k not in have]
        if missing:
            issues.append(question("reconcile_key_missing", sid, PendingReason.COLUMN_MISSING,
                                   side=side, columns=missing))
    sentences = evidence_sentences(step, turns)
    known = [c for have in sides if have for c in have]
    uncovered = [m for m in _mentions(sentences)
                 if _names(m, known) and not _names(m, keys)]
    if uncovered:
        issues.append(question("reconcile_key_not_covered", sid,
                               PendingReason.BUSINESS_CHECK_FAILED, said=uncovered, keys=keys))
    issues += _tolerance_issues(sid, spec, sentences)
    for key in keys:
        kinds = {_kind(_column_values(_frame(i, ir, samples, frames), key) or [])
                 for i in inputs[:2]} - {None}
        if len(kinds) > 1:
            issues.append(question("key_type_mismatch", sid, PendingReason.BUSINESS_CHECK_FAILED,
                                   column=key))
    issues += _key_normalize_issues(sid, spec.get("key_normalize"))
    return issues


def _tolerance_issues(sid: str, spec: Mapping[str, Any], sentences: Sequence[str]
                      ) -> list[IrIssue]:
    amounts = [a for s in sentences for a in read_amounts(s)]
    tolerance = spec.get("tolerance", 0) or 0
    if any(pct for _, pct in amounts):
        return [question("tolerance_unit_percent", sid, PendingReason.BUSINESS_CHECK_FAILED,
                         tolerance=tolerance)]
    stated = sorted({v for v, _ in amounts})
    if not stated:
        return [] if tolerance == 0 else [question(
            "tolerance_not_stated", sid, PendingReason.BUSINESS_CHECK_FAILED,
            tolerance=tolerance)]
    if len(stated) == 1 and float(tolerance) == stated[0]:
        return []
    return [question("tolerance_mismatch", sid, PendingReason.BUSINESS_CHECK_FAILED,
                     tolerance=tolerance, stated=stated)]


def _key_normalize_issues(sid: str, names: Any) -> list[IrIssue]:
    unknown = [n for n in names or [] if n not in KEY_NORMALIZERS]
    return [question("normalizer_unknown", sid, PendingReason.RULE_NOT_EXPRESSIBLE,
                     normalizers=unknown)] if unknown else []


def _concat_issues(step: Mapping[str, Any], turns: Sequence[str],
                   cols: Mapping[str, list[str] | None]) -> list[IrIssue]:
    sides = [cols.get(i) for i in step.get("inputs") or []]
    if len(sides) < 2 or any(s is None for s in sides):
        return []
    shared = [m for m in _mentions(evidence_sentences(step, turns))
              if all(_names(m, s) for s in sides)]
    return [question("concat_should_join", step.get("id", ""),
                     PendingReason.BUSINESS_CHECK_FAILED, on=shared)] if shared else []


def _join_issues(step: Mapping[str, Any], ir: Mapping[str, Any],
                 cols: Mapping[str, list[str] | None], samples, frames) -> list[IrIssue]:
    sid, spec = step.get("id", ""), step.get("join")
    if not isinstance(spec, Mapping):
        return []
    inputs = list(step.get("inputs") or [])
    issues: list[IrIssue] = []
    for n, side in enumerate(inputs):
        need = [nfc(c) for c in (spec.get("left_on") if n == 0 else spec.get("right_on")) or []]
        have = cols.get(side)
        missing = [c for c in need if have is not None and c not in have]
        if missing:
            issues.append(question("join_key_missing", sid, PendingReason.COLUMN_MISSING,
                                   side=side, columns=missing))
    dup = []
    for n, side in enumerate(inputs[:2]):
        frame = _frame(side, ir, samples, frames)
        on = (spec.get("left_on") if n == 0 else spec.get("right_on")) or []
        vals = [_column_values(frame, c) for c in on]
        if frame and vals and all(v is not None for v in vals):
            counts = Counter(zip(*vals))
            dup.append({k for k, c in counts.items() if c > 1})
    if len(dup) == 2 and dup[0] & dup[1]:
        issues.append(question("join_many_to_many", sid, PendingReason.BUSINESS_CHECK_FAILED))
    return issues + _key_normalize_issues(sid, spec.get("key_normalize"))


def _rule_normalizer_issues(step: Mapping[str, Any]) -> list[IrIssue]:
    rule = step.get("rule")
    names = [s["normalize"].get("normalizer") for s in (rule or {}).get("steps") or []
             if isinstance(s, Mapping) and isinstance(s.get("normalize"), Mapping)] \
        if isinstance(rule, Mapping) else []
    unknown = [n for n in names if transform_normalizer(str(n)) is None]
    return [question("normalizer_unknown", step.get("id", ""),
                     PendingReason.RULE_NOT_EXPRESSIBLE, normalizers=unknown)] if unknown else []


def business_issues(ir: Mapping[str, Any], *, turns: Sequence[str],
                    samples: Sequence[Mapping[str, Any]] = (),
                    frames: Mapping[str, Mapping[str, Any]] | None = None) -> list[IrIssue]:
    """Every D-8 finding of ``ir``. ``frames`` (optional) = dry-run output per element id
    (``{"columns", "rows"}``) for the sample-based checks; sources fall back to their
    sample file. Evidence must already be located (``assemble``)."""
    turns = [nfc(t) for t in turns]
    cols = stream_columns(ir, samples)
    issues: list[IrIssue] = []
    for step in ir.get("steps") or []:
        if not isinstance(step, Mapping):
            continue
        kind = step.get("kind")
        if kind == "reconcile":
            issues += _reconcile_issues(step, ir, turns, cols, samples, frames)
        elif kind == "merge_concat":
            issues += _concat_issues(step, turns, cols)
        elif kind == "join":
            issues += _join_issues(step, ir, cols, samples, frames)
        issues += _rule_normalizer_issues(step)
    return issues


__all__ = ["business_issues", "read_amounts"]
