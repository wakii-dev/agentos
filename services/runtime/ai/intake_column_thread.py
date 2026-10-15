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
works).
"""
from __future__ import annotations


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
        out = out | {f"{c}_left" for c in out} | {f"{c}_right" for c in out} | {"_match"}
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
    """P0-A: one contract issue per op that references a column ABSENT from the KNOWN sampled
    header AND not produced upstream. ``make_issue(code, where, detail)`` builds the issue row
    (same shape as every other contract issue); ``code`` is COLUMN_NOT_IN_SAMPLE.
    ``known_columns`` empty/None ⇒ [] (header unknown, cannot judge).

    Threads PRODUCED columns through the chain (the SAME :func:`_thread_known_after_op`
    accumulation :func:`unresolved_columns` uses) so the FE soft-warn, the readiness gate and
    this contract gate judge fidelity IDENTICALLY — a composed chain whose ops reference
    UPSTREAM-derived columns (the reconciliation ``rename → derive MAP → reconcile → classify``
    shape: MAP / NetAmount_left / _match …) does NOT trip the gate. Only a column NO upstream
    op produced (a genuine phantom SOURCE column) is reported — fail-loud preserved. Pure."""
    if not known_columns:
        return []
    referenced_columns, _produced = _primitives()
    known = {c for c in known_columns if isinstance(c, str)}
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
            missing = sorted(c for c in referenced_columns(op) if c not in known)
            if missing:
                where = f"step:{sid}:op:{op.get('id') or op.get('kind') or '?'}"
                named = ", ".join(repr(c) for c in missing)
                out.append(make_issue(
                    code, where,
                    f"op references column(s) {named} not present in the sampled header",
                ))
            # Thread this op's produced columns so a downstream op referencing them
            # (the composed reconciliation chain) is not false-flagged.
            known = _thread_known_after_op(known, op)
    return out


__all__ = [
    "unresolved_columns",
    "column_fidelity_contract_issues",
    "_thread_known_after_op",
]
