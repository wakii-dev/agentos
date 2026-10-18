"""Phantom-column THREADING — does an op-chain reference a column the sample header
does not have AND no upstream op produced?

Split out of ``intake_column_check`` (500-LOC guardrail) — the "extract column refs"
primitives (``referenced_columns`` / ``produced_columns``) stay there; the chain-level
THREADING that walks an op-chain accumulating produced columns lives here. ``intake_
column_check`` re-exports :func:`unresolved_columns` + :func:`column_fidelity_contract_issues`
at its module end so every existing importer keeps working UNCHANGED.

Both consumers (the confirm-time readiness gate via ``unresolved_columns`` and the
activate/contract gate via ``column_fidelity_contract_issues``) thread the SAME way
(:func:`_thread_known_after_op`) so they judge fidelity IDENTICALLY — a composed
reconciliation chain whose ops reference UPSTREAM-derived columns (MAP / NetAmount_left /
_match …) does NOT trip the gate, while a genuine phantom SOURCE column still fails loud.

Pure + deterministic, no I/O. Imports ``referenced_columns`` / ``produced_columns`` from
``intake_column_check`` LAZILY (inside the functions) — ``intake_column_check`` re-exports
the two public functions here at its module end, so a top-level import either way would
cycle; the deferred import makes the load order irrelevant (importing EITHER module first
works). The leaf ``_intake_column_refs`` imports nothing from here, so it is a plain
top-level import.
"""
from __future__ import annotations

import difflib

from ._intake_column_refs import (
    CLOSED_VALUE_DOMAINS,
    closed_domain_violations,
    op_predicate_exprs,
)


def _primitives():
    """Lazy handle to the column-ref extraction primitives (deferred to break the
    intake_column_check ⇄ this-module re-export cycle; cached in sys.modules after first)."""
    from .intake_column_check import produced_columns, referenced_columns

    return referenced_columns, produced_columns


def _thread_known_after_op(known: set[str], op: dict) -> set[str]:
    """The known-column set AFTER ``op`` runs: prior ``known`` PLUS :func:`produced_columns`,
    PLUS — for a ``reconcile`` — the outer-join's suffixed output.

    ``reconcile`` does ``left.merge(right, on=key, how='outer', suffixes=('_left','_right'),
    indicator=True)`` then adds ``_match`` — so a shared column becomes ``<col>_left`` +
    ``<col>_right`` downstream (a key/one-side-only column keeps its bare name), and the
    classify/finalize ops read exactly those. ``produced_columns`` cannot enumerate them
    from the op alone (it does not know the shared set), but HERE ``known`` already holds
    every upstream column, so we fan it into the suffixed pairs + ``_match``. PERMISSIVE
    (consistent with :func:`produced_columns`): may credit a ``_left`` the merge kept bare —
    never a false-positive; a rarer miss is caught by the run engine. Returns a NEW set."""
    _refs, produced_columns = _primitives()
    out = known | produced_columns(op)
    kind = str(op.get("op") or op.get("kind") or "").strip().lower()
    if kind == "reconcile":
        # Permissive fan-out over ``known`` (BEFORE produced_columns): produced_columns now
        # models reconcile's own suffix pair exactly, so suffixing ``out`` again minted junk
        # (``so_tien_left_left``) that leaked into the picker provenance.
        out = out | {f"{c}_left" for c in known} | {f"{c}_right" for c in known} | {"_match"}
    return out


def unresolved_columns(transforms: list[dict], known_columns: list[str]) -> list[str]:
    """The column refs across ``transforms`` that are NOT in ``known_columns`` NOR produced
    by an upstream step — the phantom columns a chain references but neither the real sample
    header nor any prior op supplies.

    Threads PRODUCED columns through the chain (``known`` accumulates each op's
    :func:`produced_columns`, plus a ``reconcile``'s ``_left``/``_right``/``_match`` fan-out
    via :func:`_thread_known_after_op`) so a legitimate ``derive MAP → group by MAP`` — or
    the composed reconciliation's ``rename → reconcile → classify`` — never false-flags a
    produced column. CASE-SENSITIVE, DEDUPED, ORDER-STABLE (first appearance). EMPTY
    ``known_columns`` ⇒ ``[]`` (cannot judge before a sample). Pure; never raises."""
    if not known_columns:
        return []  # cannot judge yet — no sample columns
    referenced_columns, _produced = _primitives()
    known = {c for c in known_columns if isinstance(c, str)}
    seen: set[str] = set()
    out: list[str] = []
    for op in transforms or []:
        if not isinstance(op, dict):
            continue
        for col in sorted(referenced_columns(op)):
            if col not in known and col not in seen:
                seen.add(col)
                out.append(col)
        # A later op may reference THIS op's output (derived/aggregated/renamed column, or
        # a reconcile's _left/_right/_match) — thread it into the known set.
        known = _thread_known_after_op(known, op)
    return out


def column_fidelity_contract_issues(
    steps: list, known_columns: list[str] | None, *, make_issue, code: str,
) -> list[dict]:
    """P0-A: contract issues for an op-chain judged against the columns that really exist at
    each step — a column the data does not have, or a VALUE the column can never hold.

    ``make_issue(code, where, detail)`` builds the issue row (same shape as every other
    contract issue); ``code`` is COLUMN_NOT_IN_SAMPLE. ``known_columns`` empty/None ⇒ []
    (header unknown, cannot judge — the documented defer-to-dry-run stance).

    Threads PRODUCED columns through the chain (the SAME :func:`_thread_known_after_op`
    accumulation :func:`unresolved_columns` uses) so the FE soft-warn, the readiness gate and
    this contract gate judge fidelity IDENTICALLY — a composed chain whose ops reference
    UPSTREAM-derived columns (the reconciliation ``rename → derive MAP → reconcile → classify``
    shape: MAP / NetAmount_left / _match …) does NOT trip the gate. Only a column NO upstream
    op produced (a genuine phantom SOURCE column) is reported — fail-loud preserved.

    TWO findings, both silent-wrong at run and both fixable from the message alone:

    * a PHANTOM COLUMN — the message now NAMES the columns, the nearest real name and what
      IS available at that step (:func:`humanize_missing_columns`), because the static
      per-code line ("hãy chọn lại đúng tên cột thật") told neither the user nor the model
      WHICH name to pick;
    * a PHANTOM VALUE on a closed-vocabulary column (:func:`closed_domain_violations`) —
      ``col['_match'] == 'none'`` parses, runs, and matches nothing, so the check reports no
      row and the flow looks healthy. Reported only when an upstream op PRODUCED that column
      (in practice the ``reconcile`` that owns the name), never when it merely appears in the
      sampled header — so a user file that happens to carry such a name is not judged against
      a vocabulary that is not its own. Pure."""
    if not known_columns:
        return []
    referenced_columns, produced_columns = _primitives()
    known = {c for c in known_columns if isinstance(c, str)}
    #: Closed-vocabulary columns PRODUCED by an upstream op (``_match`` after a reconcile) —
    #: the only ones whose value domain this gate knows, hence the only ones it judges.
    closed: set[str] = set()
    out: list[dict] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        sid = step.get("id") or "<unknown>"
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            where = f"step:{sid}:op:{op.get('id') or op.get('kind') or '?'}"
            missing = sorted(c for c in referenced_columns(op) if c not in known)
            if missing:
                named = ", ".join(repr(c) for c in missing)
                row = make_issue(
                    code, where,
                    f"op references column(s) {named} not present in the sampled header",
                )
                # Dynamic friendly message (column names + did_you_mean cannot flow through
                # the static per-code humanizer — same split as filter_complement_check).
                row["message"] = humanize_missing_columns(missing, sorted(known))
                out.append(row)
            for column, literal, allowed in _op_closed_domain_violations(op, closed):
                row = make_issue(
                    code, where,
                    f"check compares {column!r} with {literal!r}, which is not one of its "
                    f"real values {list(allowed)}",
                )
                row["message"] = humanize_closed_domain(column, literal, allowed)
                out.append(row)
            # Thread this op's produced columns so a downstream op referencing them
            # (the composed reconciliation chain) is not false-flagged.
            closed |= produced_columns(op) & set(CLOSED_VALUE_DOMAINS)
            known = _thread_known_after_op(known, op)
    return out


def _op_closed_domain_violations(
    op: dict, closed: set[str],
) -> list[tuple[str, str, tuple[str, ...]]]:
    """The ``(column, literal, allowed)`` violations in ONE op's predicates, restricted to
    the closed-vocabulary columns an UPSTREAM op actually produced (``closed``). Order-stable,
    deduped across the op's expressions. Pure."""
    if not closed:
        return []
    out: list[tuple[str, str, tuple[str, ...]]] = []
    seen: set[tuple[str, str]] = set()
    for expr in op_predicate_exprs(op):
        for column, literal, allowed in closed_domain_violations(expr):
            if column in closed and (column, literal) not in seen:
                seen.add((column, literal))
                out.append((column, literal, allowed))
    return out


# ── human (Vietnamese) messages ──────────────────────────────────────────────────────
# Dynamic per-finding copy, so it CANNOT flow through the static per-code humanizer in
# ``contract_validator`` (the precedent is ``filter_complement_check.humanize_overlap``).
# Read by two audiences in the same turn: the person in the readiness checklist, and the
# MODEL via the T-2 contract feedback (``_chat_contract_feedback._shape`` forwards ``code``
# + ``where`` + ``message`` only) — which is the point: a verdict that does not name the
# real columns/values leaves the model to guess the same wrong name again.

#: How many available columns the did-you-mean hint lists before eliding. Capped for the
#: model's token budget; the elision is always REPORTED (never a silent truncation).
_MAX_AVAILABLE_LISTED = 12


def _available_hint(available: list[str]) -> str:
    """``Các cột có ở bước này: a, b, c (…và N cột khác).`` — elision always reported."""
    if not available:
        return ""
    listed = available[:_MAX_AVAILABLE_LISTED]
    more = len(available) - len(listed)
    tail = f" (…và {more} cột khác)" if more > 0 else ""
    return f" Các cột có ở bước này: {', '.join(listed)}{tail}."


def humanize_missing_columns(missing: list[str], available: list[str]) -> str:
    """The friendly VI line for a phantom-column finding: which column is absent, the
    nearest real name (difflib, DISPLAY-ONLY — never auto-applied to the op), and what IS
    available at that step."""
    named = ", ".join(f"“{c}”" for c in missing)
    near = [
        f"“{m}” → “{n[0]}”"
        for m, n in ((m, difflib.get_close_matches(m, available, n=1, cutoff=0.6))
                     for m in missing)
        if n
    ]
    hint = f" Có phải ý bạn là {', '.join(near)}?" if near else ""
    return (
        f"Bước này dùng cột {named} nhưng dữ liệu ở bước này không có cột đó."
        f"{hint}{_available_hint(available)}"
    )


def humanize_closed_domain(column: str, literal: str, allowed: tuple[str, ...]) -> str:
    """The friendly VI line for a comparison against an impossible value: the column, the
    bad literal, every real value, and the nearest one."""
    near = difflib.get_close_matches(literal, list(allowed), n=1, cutoff=0.4)
    suggest = f" Gần nhất là “{near[0]}”." if near else ""
    return (
        f"Điều kiện so sánh cột “{column}” với giá trị “{literal}” — giá trị này không bao "
        f"giờ xuất hiện, nên điều kiện sẽ luôn sai (hoặc luôn đúng). Các giá trị thật của "
        f"cột “{column}”: {', '.join(allowed)}.{suggest}"
    )


__all__ = [
    "unresolved_columns",
    "column_fidelity_contract_issues",
    "humanize_closed_domain",
    "humanize_missing_columns",
    "_thread_known_after_op",
]
