"""Op grounding gate — every analysis operation is backed by the person's own words
(spec ``teach-recorded-workflow-e2e`` R-2 / R-9, D-2; golden round 2, cause groups G4 +
"extra steps nobody asked for").

Harness mapping (rules §0): **Context** (an operation exists because the person asked for
it — the model points at the words, the harness checks they are really there) +
**Validation** (a rule becomes an operation only when its parameters are concrete and
grounded; otherwise the person is asked — R-9 "Tím hỏi lại", never a guessed op).

Applied to MODEL output before composition (``_analysis_grounding.ground_analysis``):

1. **Evidence.** Each ``detailed_operations[]`` item carries ``quote`` — the person's words
   asking for it. The quote must be a phrase (≥ :data:`MIN_QUOTE_WORDS` words) found in the
   person's INSTRUCTION lines (:func:`text_provenance` — pasted header lines, table / CSV
   rows and fenced / quoted blocks are data, never a request) after normalisation (case,
   diacritics, punctuation, spacing; ``…`` splits it into segments, each must be found). No quote / not found ⇒ the op is DROPPED and
   counted (``analysis.grounding.ops``) — never composed.
2. **Rule parameters** (kinds in :data:`RULE_OP_KINDS`). The rule's evidence — the
   structured ``rule`` object, else the structured items of ``params_sketch`` — must meet
   the requirement of its rule type (:data:`RULE_REQUIREMENTS`, the operator taxonomy):
   every column it names is written in the person's text, or in the known sample headers,
   or is a check ``column_role``; a COMPARING rule (filter / flag) also needs an operator
   and an operand — values that are literals of the quote (numbers compared as numbers),
   values of that column in the sample rows, a known column or :data:`RUN_DATE`, or a
   second grounded column; a non-comparing rule (aggregate, normalize, dedupe, derive,
   rename, sort…) needs only its columns (a derive: its input columns or its expression).
   A missing / unknown column, a missing operator or operand, a value nobody wrote, or an
   ``open_question`` ⇒ the op is HELD: kept with ``grounded: false`` + ``open_question``
   (+ ``grounding_issues``), and listed in ``analysis.rule_questions`` — the composer asks,
   it does not build it (``_compose_sources.hold_open_questions``).

3. **Repaired rules** (``repaired: true`` — the rule evidence was filled in by the ONE
   validation-driven repair turn, ``_job_analyzer_repair.mark_repaired``). A repair may only
   COMPLETE structure the person wrote: every column it names must be written on an
   instruction line (a sample header proves the column exists, not that the person meant
   it), every operand must be a literal of the quote / ``RUN_DATE`` / such a column, and a
   repaired whole-row rule (no column) has nothing of the person's to stand on — any miss
   ⇒ held (``repair_not_grounded``) and asked, never built (review R6a / tc18).

Structural only: the checks read field presence, the closed vocabularies of the schema and
the person's text — there is no list of "vague words". Pure + deterministic; nothing here
names a business process.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping

from ._text_provenance import (  # noqa: F401 — re-exported (one parser, moved R5)
    header_cells, header_line, instruction_text, text_provenance,
)

#: Analysis op kinds that are RULES on one table (the ones the composer may hold).
RULE_OP_KINDS: frozenset[str] = frozenset({"transform", "detect", "aggregate"})
#: Comparison operators of the ``rule`` evidence object (schema vocabulary — the tool
#: schema ``_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA`` imports this list).
OPERATORS: tuple[str, ...] = ("eq", "ne", "gt", "gte", "lt", "lte", "contains", "not_contains",
                              "in", "not_in", "between", "is_empty", "not_empty")
#: Operators with no operand (the column alone is tested).
_UNARY = frozenset({"is_empty", "not_empty"})

#: OPERATOR TAXONOMY — what a rule of each type must name to be built (golden round 3).
#: The requirement classes:
#:
#: * ``compare``          — keeps / flags rows by comparing a column: ≥ 1 grounded column, an
#:   operator from :data:`OPERATORS`, and (unless unary) a grounded OPERAND — every value a
#:   literal of the quote / a sample value of that column / a known column / ``RUN_DATE``,
#:   or, with no value, a second grounded column (column-vs-column comparison).
#: * ``columns``          — acts on named columns: ≥ 1 column, every one grounded.
#: * ``columns_if_named`` — a deterministic WHOLE-ROW op when it names no column (drop exact
#:   duplicate rows / fully empty rows — the tool schema's own contract); the columns it
#:   names are grounded.
#:
#: A ``normalize`` / ``aggregate`` naming no column is NOT a whole-table rule (golden round
#: 5, orchestrator decision): "normalise the data" / "sum it" says neither what nor which
#: column — not deterministic (R-9), and it composes a step that does nothing asked — so it
#: needs its columns (``columns``) and is otherwise asked back.
#: * ``derive``           — a new column from an expression: the input columns it names are
#:   grounded; naming none, it needs the expression (``values``) — a constant / literal
#:   expression is grounded by the op's quote, which the evidence check already verified.
#:
#: Values of non-``compare`` rules are not operands (an aggregate's function, a rename's new
#: name, a derive's expression) and are never checked as literals.
RULE_REQUIREMENTS: dict[str, str] = {
    "filter": "compare", "flag": "compare",
    "dedupe": "columns_if_named", "drop_empty": "columns_if_named",
    "rename": "columns", "derive": "derive",
    "normalize": "columns", "aggregate": "columns",
    "sort": "columns",
}
#: Rule types of the ``rule`` evidence object (schema vocabulary — imported by the schema).
RULE_TYPES: tuple[str, ...] = tuple(RULE_REQUIREMENTS)
#: An op KIND that names its rule type by itself (an ``aggregate`` op with no structured
#: items is still an aggregate; a ``transform`` / ``detect`` with none says nothing).
_KIND_RULE_TYPE = {"aggregate": "aggregate"}
#: The value meaning "the day the run happens" (a system literal, e.g. overdue = before it).
RUN_DATE = "RUN_DATE"
#: A quote is a phrase: at least this many words.
MIN_QUOTE_WORDS = 2
#: ``params_sketch`` / ``rule`` keys whose values NAME the columns an op creates (shared with
#: the placement pass, ``_column_ownership``).
CREATE_KEYS: frozenset[str] = frozenset({"new_name", "as", "output_column", "target_column"})
#: Check roles (``business_rules[].check.column_role``) resolve to a real column at synthesis.
_CHECK_ROLES = frozenset({"amount_diff", "amount", "date", "count"})
_QUOTE_CHARS = 120
_VERSION = 1

_SEGMENT_RE = re.compile(r"\.\.\.|…")
_NUMBER_RE = re.compile(
    r"(\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?)\s*(%|k\b|tr\b|triệu|trieu|nghìn|nghin|ngàn|ngan|tỷ|ty\b)?",
    re.IGNORECASE)
_SCALE = {"k": 1e3, "nghìn": 1e3, "nghin": 1e3, "ngàn": 1e3, "ngan": 1e3, "tr": 1e6,
          "triệu": 1e6, "trieu": 1e6, "tỷ": 1e9, "ty": 1e9}


def fold(text: Any) -> str:
    """Comparable form: NFD without combining marks (``đ`` → ``d``), casefolded,
    punctuation → space, single spaces. "Hoá đơn  HUỶ!" == "hoa don huy"."""
    s = unicodedata.normalize("NFD", str(text or "").casefold().replace("đ", "d"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def quote_in_text(quote: Any, text: Any) -> bool:
    """True when ``quote`` is written in ``text`` (normalised substring). ``…`` / ``...``
    split a quote into segments: each must be a phrase (≥ :data:`MIN_QUOTE_WORDS` words)
    and they must be found IN ORDER (review CMP-13). An empty side is never found."""
    t = f" {fold(text)} "
    segments = [fold(s) for s in _SEGMENT_RE.split(str(quote or ""))]
    segments = [s for s in segments if s]
    if not (t.strip() and segments):
        return False
    if len(segments) > 1 and any(len(s.split()) < MIN_QUOTE_WORDS for s in segments):
        return False
    pos = 0
    for seg in segments:
        at = t.find(f" {seg} ", pos)
        if at < 0:
            return False
        pos = at + len(seg) + 1
    return True


def is_phrase(quote: Any) -> bool:
    return len(fold(quote).split()) >= MIN_QUOTE_WORDS


def _numbers(raw: str) -> set[float]:
    """Every number written in ``raw`` (VN/EN separators, ``%``, k/nghìn/triệu/tỷ)."""
    out: set[float] = set()
    for digits, unit in _NUMBER_RE.findall(raw):
        compact = re.sub(r"\s", "", digits)
        cands = {re.sub(r"[.,]", "", compact)}
        if re.search(r"[.,]\d{1,2}$", compact):           # a decimal part: 1,5 / 2.25
            head, tail = re.split(r"[.,](?=\d{1,2}$)", compact)
            cands.add(re.sub(r"[.,]", "", head) + "." + tail)
        for c in cands:
            try:
                n = float(c)
            except ValueError:
                continue
            out.add(n)
            key = unit.casefold() if unit else ""
            if key == "%":
                out.add(n / 100)
            elif key in _SCALE:
                out.add(n * _SCALE[key])
    return out


def _value_in_quote(value: str, quote: str) -> bool:
    if quote_in_text(value, quote):
        return True
    nums = _numbers(value)
    return bool(nums) and bool(nums & _numbers(quote))


def _strings(v: Any) -> list[str]:
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if isinstance(x, (str, int, float)) and str(x).strip()]
    return [str(v)] if isinstance(v, (str, int, float)) and str(v).strip() else []


_COLUMN_KEYS = ("column", "columns", "column_role", "group_by", "old_name", "field", "by")


def _from_mapping(item: Mapping[str, Any], default_type: str = "") -> dict[str, Any]:
    """Normalise one evidence item. An operator counts only when it is in :data:`OPERATORS`;
    a rule-type word in the operator field (``{"op": "aggregate"}``) names the type. A column
    named inside an operand OBJECT (``"values": [{"column": "X", "aggregation": "sum"}]``) is
    a column the rule names, like a top-level one."""
    cols: list[str] = []
    operands = [x for k in ("values", "value") for x in (
        item.get(k) if isinstance(item.get(k), list) else [item.get(k)])
        if isinstance(x, Mapping)]
    for source in (item, *operands):
        for key in _COLUMN_KEYS:
            cols += _strings(source.get(key))
    rtype = str(item.get("type") or "").strip().lower()
    word = str(item.get("operator") or item.get("op") or "").strip().lower()
    if rtype not in RULE_REQUIREMENTS and word in RULE_REQUIREMENTS:
        rtype = word
    return {"type": rtype or default_type,
            "columns": cols,
            "operator": word if word in OPERATORS else "",
            "values": _strings(item.get("values")) + _strings(item.get("value")),
            "keep": item.get("keep") if isinstance(item.get("keep"), bool) else None}


def requirement(ev: Mapping[str, Any]) -> str:
    """The requirement class of one evidence item (:data:`RULE_REQUIREMENTS`). A type outside
    the taxonomy compares when it carries an operator, else it must name its columns."""
    if ev["type"] in RULE_REQUIREMENTS:
        return RULE_REQUIREMENTS[ev["type"]]
    return "compare" if ev["operator"] else "columns"


def rule_evidence(op: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rule's structured evidence: the ``rule`` object, else the structured items of
    ``params_sketch`` (``rules[]`` / ``checks[]`` / the sketch itself). An item counts when it
    names a column, an operator, a value or a known rule type. ``[]`` = none (an
    ``aggregate`` op is then judged as a bare aggregate — :data:`_KIND_RULE_TYPE`)."""
    default = _KIND_RULE_TYPE.get(str(op.get("kind") or "").strip().lower(), "")
    rule = op.get("rule")
    if isinstance(rule, Mapping):
        return [_from_mapping(rule, default)]
    sketch = op.get("params_sketch")
    items: list[Mapping[str, Any]] = []
    if isinstance(sketch, Mapping):
        items = [x for k in ("rules", "checks") for x in (sketch.get(k) or [])
                 if isinstance(x, Mapping)] or [sketch]
    found = [e for e in (_from_mapping(x, default) for x in items)
             if e["columns"] or e["operator"] or e["values"] or e["type"] in RULE_REQUIREMENTS]
    if not found and default:
        found = [_from_mapping({}, default)]
    return found


class _Known:
    """What the gate can check against: the person's text, sample headers, sample rows."""

    def __init__(self, text: str, headers: Iterable[Any] | None,
                 rows: list[Mapping[str, Any]] | None, verified: Iterable[str] = (),
                 instruction: str = "") -> None:
        self.text = fold(text)
        self.said = f" {fold(instruction)} "           # the person's instruction lines
        self.headers = {fold(h): str(h) for h in headers or [] if fold(h)}
        self.rows = rows or []
        self.verified = {fold(c) for c in verified}   # columns an earlier turn verified

    def column(self, col: str) -> bool:
        f = fold(col)
        if not f:
            return False
        if col.strip().lower() in _CHECK_ROLES or f in self.headers:
            return True
        if f in self.verified and not self.headers:
            return True
        return not self.headers and f" {f} " in f" {self.text} "

    def value(self, value: str, columns: list[str], quote: str) -> bool:
        if value.strip().upper() == RUN_DATE or _value_in_quote(value, quote):
            return True
        if fold(value) in self.headers:
            return True                                   # compared with another column
        f = fold(value)
        heads = {fold(c) for c in columns}
        return bool(f) and any(fold(k) in heads and f in fold(v)
                               for row in self.rows for k, v in row.items())


def _repair_issues(evidence: list[dict[str, Any]], quote: str,
                   known: _Known) -> list[dict[str, str]]:
    """Module docstring step 3: what a REPAIRED rule names that the person did not write."""
    issues: list[dict[str, str]] = []
    for ev in evidence:
        cols = ev["columns"]
        if not cols:
            issues.append({"code": "repair_not_grounded"})
        for c in cols:
            if c.strip().lower() not in _CHECK_ROLES and f" {fold(c)} " not in known.said:
                issues.append({"code": "repair_not_grounded", "column": c})
        if requirement(ev) == "compare":
            issues += [{"code": "repair_not_grounded", "value": v} for v in ev["values"]
                       if not (v.strip().upper() == RUN_DATE or _value_in_quote(v, quote)
                               or f" {fold(v)} " in known.said)]
    return issues


def rule_issues(op: Mapping[str, Any], known: _Known) -> list[dict[str, str]]:
    """Why a rule op cannot be built as written (``[]`` = grounded) — per evidence item, the
    requirement of its class (:data:`RULE_REQUIREMENTS`); a repaired rule also meets step 3
    of the module docstring."""
    evidence = rule_evidence(op)
    if not evidence:
        return [{"code": "rule_missing"}]
    quote = str(op.get("quote") or "")
    issues: list[dict[str, str]] = []
    if op.get("repaired") is True and known.said.strip():
        issues += _repair_issues(evidence, quote, known)
    for ev in evidence:
        need, cols = requirement(ev), ev["columns"]
        issues += [{"code": "column_unknown", "column": c} for c in cols if not known.column(c)]
        if not cols and (need in ("compare", "columns") or (need == "derive"
                                                           and not ev["values"])):
            issues.append({"code": "column_missing"})
        if need != "compare":
            continue
        if not ev["operator"]:
            issues.append({"code": "operator_missing"})
        elif ev["operator"] not in _UNARY:
            if ev["values"]:
                issues += [{"code": "value_not_literal", "value": v} for v in ev["values"]
                           if not known.value(v, cols, quote)]
            elif len(cols) < 2:                    # ≥ 2 columns: compared with each other
                issues.append({"code": "value_missing"})
    return issues


def question_for(op: Mapping[str, Any], issue: Mapping[str, str]) -> str:
    """ONE question for the person (persona copy: em / anh chị), keyed by the issue."""
    q = " ".join(str(op.get("quote") or op.get("description") or "").split())[:_QUOTE_CHARS]
    code = issue.get("code")
    if code == "column_unknown":
        return (f"Quy tắc “{q}”: em chưa thấy cột “{issue.get('column')}” trong dữ liệu — "
                "anh chị muốn áp lên cột nào?")
    if code == "column_missing":
        return f"Quy tắc “{q}” áp lên cột nào của dữ liệu?"
    if code == "value_not_literal":
        return (f"Quy tắc “{q}”: giá trị “{issue.get('value')}” em không thấy trong lời anh "
                "chị dặn — cụ thể là giá trị hay ngưỡng nào?")
    if code in ("operator_missing", "value_missing"):
        return (f"Quy tắc “{q}”: cụ thể giữ hay bỏ những dòng nào — cột nào, bằng hoặc "
                "lớn hơn giá trị nào?")
    return f"Quy tắc “{q}” cụ thể là lọc / đổi cột nào, theo giá trị nào?"


_VOLATILE = ("grounded", "grounding_issues", "open_question", "question_by")


def _release(op: Mapping[str, Any]) -> dict[str, Any]:
    """The op as grounded: verdict fields cleared (a gate-made question goes with them;
    a model's question on a non-rule op is kept — the composer does not hold those)."""
    drop = {"grounded", "grounding_issues", "question_by"}
    if op.get("question_by") == "gate":
        drop.add("open_question")
    return {**{k: v for k, v in op.items() if k not in drop}, "grounded": True}


def _same(op: Mapping[str, Any], before: Mapping[str, Any]) -> bool:
    """``op`` is ``before`` re-emitted: equal but for the verdict fields."""
    return {k: v for k, v in op.items() if k not in _VOLATILE} == \
        {k: v for k, v in before.items() if k not in _VOLATILE}


def _prior_index(prior: Mapping[str, Any] | None) -> dict[tuple[str, str], dict[str, Any]]:
    """Verified ops of an earlier analysis, keyed by (kind, description)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for op in (prior or {}).get("detailed_operations") or []:
        if isinstance(op, dict) and op.get("grounded") is True:
            out.setdefault((str(op.get("kind") or ""), fold(op.get("description"))), op)
    return out


def _hold(op: dict[str, Any], issues: list[dict[str, str]]) -> dict[str, Any]:
    model_q = " ".join(str(op.get("open_question") or "").split())
    return {**op, "grounded": False, "grounding_issues": issues,
            "open_question": model_q or question_for(op, issues[0]),
            "question_by": "model" if model_q else "gate"}


def ground_operations(
    analysis: dict[str, Any], text: str, *, prior: Mapping[str, Any] | None = None,
    headers: Iterable[Any] | None = None, rows: list[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Apply the gate to ``analysis.detailed_operations`` (see the module docstring).

    ``prior`` — the analysis this one refines (a chat turn): an op the gate already
    verified there keeps its verdict when unchanged, and lends its quote when the model
    dropped it. Returns ``(analysis, events)``; events carry counts, never user text."""
    ops = analysis.get("detailed_operations")
    if not isinstance(ops, list):
        return analysis, []
    verified = _prior_index(prior)
    instruction = instruction_text(text)       # quotes: the person's words, never pasted data
    known = _Known(text, headers, rows, verified=[
        c for op in verified.values() for ev in rule_evidence(op) for c in ev["columns"]],
        instruction=instruction)
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for idx, op in enumerate(ops):
        if not isinstance(op, dict):
            continue
        kind = str(op.get("kind") or "").strip().lower()
        before = verified.get((str(op.get("kind") or ""), fold(op.get("description"))))
        if before is not None and _same(op, before):
            kept.append(dict(before))
            continue
        lent = before is not None and not str(op.get("quote") or "").strip()
        if lent:
            op = {**op, "quote": before.get("quote") or ""}
        quote = op.get("quote")
        if not (lent or (is_phrase(quote) and quote_in_text(quote, instruction))):
            reason = "quote_missing" if not str(quote or "").strip() else (
                "quote_in_data" if is_phrase(quote) and quote_in_text(quote, text)
                else "quote_not_in_text")
            dropped.append({"index": idx, "kind": kind, "reason": reason})
            continue
        issues = rule_issues(op, known) if kind in RULE_OP_KINDS else []
        if kind in RULE_OP_KINDS and str(op.get("open_question") or "").strip():
            issues = issues or [{"code": "open_question"}]
        kept.append(_hold(op, issues) if issues else _release(op))
    questions = [{"op_index": i, "kind": str(op.get("kind") or "").strip().lower(),
                  "question": op["open_question"][:300],
                  "rule": " ".join(str(op.get("description") or "").split())[:300],
                  "reasons": [x["code"] for x in op["grounding_issues"]]}
                 for i, op in enumerate(kept) if op.get("grounded") is False]
    stats = {"version": _VERSION, "sketched": sum(isinstance(o, dict) for o in ops),
             "kept": len(kept) - len(questions), "held": len(questions), "dropped": dropped,
             # repair provenance (module docstring step 3): ops the repair turn completed,
             # and those of them the person's words did not bear out (asked back).
             "repaired": sum(op.get("repaired") is True for op in kept),
             "repair_held": sum(any(i.get("code") == "repair_not_grounded"
                                    for i in op.get("grounding_issues") or []) for op in kept)}
    grounding = dict(analysis.get("grounding") or {}) \
        if isinstance(analysis.get("grounding"), dict) else {}
    events = []
    in_data = sum(d["reason"] == "quote_in_data" for d in dropped)
    if in_data:
        events.append(f"grounding: {in_data} op(s) quoted only from pasted data — dropped")
    if len(dropped) > in_data:
        events.append(f"grounding: {len(dropped) - in_data} op(s) without a quote in the text"
                      " — dropped")
    if questions:
        events.append(f"grounding: {len(questions)} rule op(s) not grounded — asked back")
    return {**analysis, "detailed_operations": kept, "rule_questions": questions,
            "grounding": {**grounding, "ops": stats}}, events


def created_columns(op: Any) -> list[str]:
    """The columns ``op`` creates (names under :data:`CREATE_KEYS` of its ``params_sketch``
    / ``rule``)."""
    out: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, Mapping):
            for k, v in value.items():
                if str(k).lower() in CREATE_KEYS:
                    out.extend(_strings(v))
                else:
                    walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    if isinstance(op, Mapping):
        walk(op.get("params_sketch"))
        walk(op.get("rule"))
    return out


def regate_rule_ops(analysis: dict[str, Any], *, headers: Iterable[Any],
                    rows: list[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Re-check the RULE ops of a grounded analysis against the real sample (compose time):
    the headers are now definitive. A gate-held op that the sample grounds is released; a
    grounded op whose column the sample lacks is held. A column an EARLIER op creates
    (derive / rename / aggregate ``as`` — :func:`created_columns`, analysis order) is known
    from that op on (review CMP-5). Model-raised questions and a repair the person's words
    do not bear out (``repair_not_grounded``) stay asked. Unstamped (legacy) analyses and
    ops without a verdict are returned unchanged."""
    if not isinstance((analysis.get("grounding") or {}).get("ops")
                      if isinstance(analysis.get("grounding"), dict) else None, dict):
        return analysis
    known = _Known("", headers, rows)
    out: list[Any] = []
    for op in analysis.get("detailed_operations") or []:
        kind = str(op.get("kind") or "").strip().lower() if isinstance(op, dict) else ""
        held_repair = isinstance(op, dict) and any(
            i.get("code") == "repair_not_grounded" for i in op.get("grounding_issues") or [])
        if kind not in RULE_OP_KINDS or op.get("grounded") is None \
                or op.get("question_by") == "model" or not known.headers or held_repair:
            out.append(op)
        else:
            issues = rule_issues(op, known)
            out.append(_hold(op, issues) if issues else _release(op))
        if known.headers and isinstance(out[-1], dict) and out[-1].get("grounded") is not False:
            known.headers.update({fold(c): c for c in created_columns(out[-1]) if fold(c)})
    questions = [{"op_index": i, "kind": str(op.get("kind") or "").strip().lower(),
                  "question": op["open_question"][:300],
                  "rule": " ".join(str(op.get("description") or "").split())[:300],
                  "reasons": [x["code"] for x in op.get("grounding_issues") or []]}
                 for i, op in enumerate(out) if isinstance(op, dict) and op.get("grounded") is False]
    return {**analysis, "detailed_operations": out, "rule_questions": questions}


__all__ = ["CREATE_KEYS", "MIN_QUOTE_WORDS", "OPERATORS", "RULE_OP_KINDS", "RULE_REQUIREMENTS", "RULE_TYPES",
           "RUN_DATE", "created_columns", "fold", "ground_operations", "header_cells", "header_line",
           "instruction_text", "is_phrase", "question_for", "quote_in_text", "regate_rule_ops",
           "requirement", "rule_evidence", "rule_issues", "text_provenance"]
