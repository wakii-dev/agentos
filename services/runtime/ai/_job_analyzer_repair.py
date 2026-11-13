"""One validation-driven REPAIR turn for the requirement analyzer.

An LLM's first analysis sometimes fails the output schema (``INVALID_ANALYSIS_OUTPUT`` — seen
1 in 4 runs on the overtime requirement) and the user only saw "Không phân tích được yêu
cầu". Retrying blind repeats the dice roll; the harness instead tells the model EXACTLY which
schema rules its output broke (the deterministic validator's own violations) and asks once for
a corrected complete output. The validator stays the gate: a repaired output is re-validated
by the caller exactly like the first one. No prompt tuning, no guessing.

The op grounding gate (``_op_grounding``) is a validator of the same output: a QUOTED rule op
that OMITS its structured evidence (no ``rule``, no columns / operator / operand) is a
missing required field — the model's to fill, exactly like a schema ``required``. Those gate
issues join the SAME problem list of the SAME one repair turn (:func:`gate_problems`); the
gate re-judges the repaired output. So does a REQUESTED notify whose ``quote`` (its evidence
field) is missing or not the person's words (final-measure-2 N1/N2): the grounding re-judges
it and, still unevidenced, asks the person. What the person must answer (a column or value they
never wrote, a question the model raised) is never sent back to the model.

A repair may only COMPLETE what the person wrote (review R6a / tc18 — a vague "bỏ mấy dòng
lạ" came back as a concrete rule on sample columns): every rule op of the repaired answer
whose quote is the quote of an op the gate listed is marked ``repaired: true``
(:func:`mark_repaired`); the gate then requires its columns and operands to be in the
person's instruction lines (``_op_grounding`` step 3), and ``grounding.ops.repaired`` /
``repair_held`` make the repair observable on the stored analysis.
"""

from __future__ import annotations

from typing import Any, Callable

from ._analysis_grounding import notify_quote_evidence
from ._op_grounding import RULE_OP_KINDS, fold, ground_operations
from ._text_provenance import text_provenance

#: Arrays the analyzer normalizes to ``[]`` when omitted (kept in lock-step with the caller).
_OPTIONAL_ARRAYS = ("human_gates", "decision_points", "data_sources", "business_rules",
                    "clarification_needed", "detailed_operations")
_MAX_LISTED = 12
#: Gate issue codes that are an OMITTED field of a quoted rule op → the ``rule`` field it
#: names ("" = the ``rule`` object itself). Content codes (``column_unknown``,
#: ``value_not_literal``, ``open_question``) are the person's to answer (R-9) — not listed.
_GATE_MISSING = {"rule_missing": "", "column_missing": "columns",
                 "operator_missing": "operator", "value_missing": "values"}


def _located(error: Any) -> str:
    """One schema error as WHERE + WHAT, in schema words only (never the model's value,
    which may carry user data): ``/data_sources/2: missing required 'description'``."""
    where = "/" + "/".join(str(p) for p in error.absolute_path)
    if error.validator == "required":
        present = error.instance if isinstance(error.instance, dict) else {}
        missing = [k for k in error.validator_value if k not in present]
        return f"{where}: missing required {', '.join(repr(k) for k in missing)}"
    if error.validator == "enum":
        allowed = ", ".join(str(v) for v in error.validator_value)
        return f"{where}: value is not one of [{allowed}]"
    if error.validator == "type":
        return f"{where}: must be of type {error.validator_value}"
    return f"{where}: violates '{error.validator}'"


def output_problems(
    analysis: dict[str, Any] | None, validate: Callable[[dict], tuple[bool, list[str]]],
    *, schema: dict[str, Any] | None = None,
) -> list[str]:
    """Schema violations of ``analysis`` after the caller's own normalization (``[]`` = ok).

    With ``schema`` every violation is listed with its location and the field it misses
    (the validator alone stops at the first one and names only the schema rule) — so the
    one repair turn can fix ALL of them instead of guessing which item broke."""
    if not isinstance(analysis, dict):
        return ["no structured analysis was returned through the tool"]
    candidate = {**{k: [] for k in _OPTIONAL_ARRAYS}, **analysis}
    ok, violations = validate(candidate)
    if ok:
        return []
    if schema is None:
        return [str(v) for v in violations]
    import jsonschema

    validator = jsonschema.validators.validator_for(schema)(schema)  # = jsonschema.validate
    located = list(dict.fromkeys(_located(e) for e in validator.iter_errors(candidate)))
    # Non-schema violations (the injection blocklist) keep their own wording.
    return located + [str(v) for v in violations if not str(v).startswith("schema_violation")]


def _gate_issues(analysis: Any, text: str) -> list[tuple[int, str]]:
    """``(op index, located problem)`` of every missing field the model can complete."""
    ops = analysis.get("detailed_operations") if isinstance(analysis, dict) else None
    out: list[tuple[int, str]] = []
    for i, op in enumerate(ops if isinstance(ops, list) else []):
        if not isinstance(op, dict) or str(op.get("open_question") or "").strip():
            continue
        gated = ground_operations({"detailed_operations": [op]}, text)[0]["detailed_operations"]
        if not gated or gated[0].get("grounded") is not False:
            continue
        for issue in gated[0].get("grounding_issues") or []:
            field = _GATE_MISSING.get(str(issue.get("code")))
            if field is not None:
                out.append((i, f"/detailed_operations/{i}: missing required 'rule'" if not field
                            else f"/detailed_operations/{i}/rule: missing required '{field}'"))
    return out


def mark_repaired(first: Any, repaired: Any, first_view: Any, text: str,
                  events: list[str] | None = None) -> Any:
    """``repaired`` with ``repaired: true`` on each rule op whose quote is the quote of an op
    of ``first`` the gate listed (judged on ``first_view`` — ``first`` with the person's
    original words). Index-aligned ``first`` / ``first_view``; ``repaired`` returned as is
    when nothing was listed."""
    listed = {i for i, _ in _gate_issues(first_view, text)}
    first_ops = first.get("detailed_operations") if isinstance(first, dict) else None
    quotes = {fold(op.get("quote")) for i, op in enumerate(first_ops or [])
              if i in listed and isinstance(op, dict) and fold(op.get("quote"))}
    if not quotes or not isinstance(repaired, dict):
        return repaired
    ops = []
    for op in repaired.get("detailed_operations") or []:
        if isinstance(op, dict) and fold(op.get("quote")) in quotes and \
                str(op.get("kind") or "").strip().lower() in RULE_OP_KINDS:
            op = {**op, "repaired": True}
        ops.append(op)
    if events is not None:
        n = sum(isinstance(o, dict) and o.get("repaired") is True for o in ops)
        events.append(f"analysis_repair: {n} rule op(s) completed by the repair")
    return {**repaired, "detailed_operations": ops}


def _notify_issue(analysis: Any, text: str) -> list[str]:
    """A REQUESTED notify whose ``quote`` (its evidence field) is missing or not the person's
    exact words — the same reading the grounding applies afterwards
    (``_analysis_grounding.notify_quote_evidence``). A quote found only in pasted data is
    not listed: data is never a request, so it is not the model's to "complete"."""
    notify = analysis.get("notify") if isinstance(analysis, dict) else None
    prov = text_provenance(text)
    if notify_quote_evidence(notify, prov["instruction"], prov["data"]) != "none":
        return []
    return ["/notify: missing required 'quote'" if not str(notify.get("quote") or "").strip()
            else "/notify/quote: must be the user's exact words"]


def gate_problems(analysis: Any, text: str) -> list[str]:
    """The grounding gates' MISSING-field issues, located like schema problems
    (``/detailed_operations/2/rule: missing required 'columns'``, ``/notify: missing
    required 'quote'``) — schema words only, never the model's value. ``[]`` = nothing the
    model can complete.

    The op gate is called as is (:func:`ground_operations`, per op — without a prior turn
    the gate judges each op on its own): an op it drops (no quote in the person's words) or
    grounds is not listed, nor one where the model itself asked the person a question. A
    requested notify without its quote in the person's words is listed
    (:func:`_notify_issue`) — still unevidenced after the repair, the person is asked."""
    return list(dict.fromkeys([*(p for _, p in _gate_issues(analysis, text)),
                               *_notify_issue(analysis, text)]))


def repair_prompt(user_prompt: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems[:_MAX_LISTED])
    return (
        f"{user_prompt}\n\nYOUR PREVIOUS ANSWER WAS REJECTED by the output-schema validator:\n"
        f"{listed}\nReturn ONE complete, corrected analysis through the tool that satisfies "
        f"the schema. Keep every field that was already correct."
    )


__all__ = ["gate_problems", "mark_repaired", "output_problems", "repair_prompt"]
