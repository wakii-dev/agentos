"""Sound spec inference for a generated agent_spec (spec Item B, R-B1).

Houses two deterministic derivations the assembler relies on:

- :func:`infer_output_schema` — the GUARANTEED output column contract (below).
- :func:`acceptance_from_operations` — the assertable acceptance criteria.

--- Output-schema inference (R-B1) ---

Derives ``{column: type}`` the interpreter **GUARANTEES** survives an agent's
operation chain, so the always-present ``AC-schema`` (``output_schema``)
acceptance criterion is a real SUBSET check that can never false-fail a spec that
actually passes a trial. The guarantee comes from the interpreter's *fail-closed*
operation semantics (an op raises ``OperationError`` if a column it needs is
absent), NOT from structure alone — so every declared column is one whose absence
would have aborted the run before acceptance is even reached.

SOUNDNESS CONTRACT — only declare a column whose presence the op GUARANTEES:

- ``transform.cast field`` → its ``to_type``. ``cast`` fail-closes if the field
  is absent, so a spec reaching acceptance is guaranteed to carry the cast column
  at the cast dtype.
- ``transform.rename map`` target ← the type carried from its source, **only when
  the source is already confident** (a cast-pinned column). ``pandas.rename``
  SILENTLY no-ops on an absent source key, so a rename of an *unknown* source may
  produce no column — declaring its target would false-fail a clean run.
- ``merge`` with ``dedupe_strategy != "none"`` → each ``dedupe_key`` column.
  ``merge`` raises ``OperationError`` if a dedupe-key column is absent from the
  concatenated frame (``operations/merge.py``: "dedupe_key columns absent"), so a
  spec that reaches acceptance is guaranteed to carry every dedupe key.
- ``merge mode=join`` → each ``join_key`` column. The join raises (KeyError →
  ``OperationError``) if a join key is missing from an input, so the joined frame
  is guaranteed to carry every join key.
- ``aggregate`` → each ``group_by`` key (kept as a column via ``as_index=False``)
  + each ``aggregations[].as`` output name. Both fail-closed: ``aggregate`` raises
  if a group key or an aggregation field is absent. ``aggregate`` REPLACES the
  frame, so it RESETS the confident set to exactly these columns — any prior
  column not re-produced does NOT survive and is dropped from inference.
- a trailing ``report`` with an explicit ``columns`` list → exactly those columns
  (``report`` fail-closes if one is absent, then selects ``data[columns]``). This
  both NARROWS any prior confident column not kept by the list AND contributes the
  report columns themselves (they are guaranteed present in the artifact frame).

Dtype caveat: a column whose dtype we cannot predict (a dedupe/join/group key, an
aggregation output, a reported column) is declared with the neutral token
``"any"``. ``acceptance._dtype_ok`` treats an unrecognised declared type as a
pass for ANY runtime dtype, so ``"any"`` asserts *presence* without risking a
dtype false-fail — declaring such a column as ``"string"`` would FALSE-FAIL a
numeric column (``is_string_dtype`` is False for numerics).

DEFERRED (NOT sound — intentionally not inferred):
- ``fetch`` output columns. The ``fetch`` executor returns the supplied external
  frame VERBATIM and validates NO columns against any declaration, so no column
  is interpreter-guaranteed to survive a fetch. Declaring fetch columns would
  false-fail whenever the fixture/upload frame lacks them.
"""

from __future__ import annotations

#: Neutral dtype token for a guaranteed-present column whose dtype we cannot
#: predict. ``acceptance._dtype_ok`` passes an unrecognised type for any runtime
#: dtype, so this asserts presence without a dtype false-fail.
_ANY_TYPE = "any"


def _normalise_cast_type(to_type: str) -> str:
    """Map a transform ``cast`` ``to_type`` onto a declared-schema dtype string.

    The acceptance ``output_schema`` check (``_dtype_ok``) compares dtype
    *families*, so we declare the same ``to_type`` token the cast used (already in
    the family vocabulary the check understands). Empty → ``"string"``.
    """
    return (to_type or "").strip() or "string"


def _apply_transform(op: dict, confident: dict[str, str]) -> None:
    """Thread a ``transform``'s cast/rename rules through the confident set."""
    for rule in op.get("params", {}).get("rules", []) or []:
        rtype = rule.get("type")
        if rtype == "cast":
            field = rule.get("field")
            if field:
                confident[field] = _normalise_cast_type(rule.get("to_type", ""))
        elif rtype == "rename":
            mapping = rule.get("map") or {}
            renamed: dict[str, str] = {}
            for old, new in mapping.items():
                if not new:
                    continue
                # Only carry a column we PROVABLY have (a cast-pinned source). A
                # rename of an un-pinned source may no-op (pandas drops the absent
                # key), so declaring its target risks a false-fail.
                carried = confident.pop(old, None)
                if carried is not None:
                    renamed[new] = carried
            # Drop any confident col whose name is being OVERWRITTEN as a rename
            # target — after the rename the old binding no longer holds.
            for new in (mapping.get(o) for o in mapping if mapping.get(o)):
                confident.pop(new, None)
            confident.update(renamed)


def _apply_merge(op: dict, confident: dict[str, str]) -> None:
    """Add the columns a ``merge`` GUARANTEES survive (dedupe / join keys).

    ``merge`` produces the UNION of its inputs' columns, none of which is known at
    spec time — EXCEPT the keys it fail-closes on: a ``dedupe_key`` (only when
    ``dedupe_strategy != "none"``, since the absence check runs only then) and a
    ``join_key`` (``mode=join``). Those raise ``OperationError`` if absent, so any
    run reaching acceptance carries them. We never DROP prior confident columns
    here: ``concat``/``join`` keep existing columns, so a column confident before
    the merge stays confident (declaring it remains sound — it cannot vanish
    without the merge or a later op erroring).
    """
    params = op.get("params", {}) or {}
    if params.get("dedupe_strategy", "none") != "none":
        for key in params.get("dedupe_key", []) or []:
            if isinstance(key, str) and key:
                confident.setdefault(key, _ANY_TYPE)
    if params.get("mode") == "join":
        join_key = params.get("join_key")
        keys = join_key if isinstance(join_key, list) else [join_key]
        for key in keys:
            if isinstance(key, str) and key:
                confident.setdefault(key, _ANY_TYPE)


def _apply_aggregate(op: dict, confident: dict[str, str]) -> dict[str, str]:
    """Return the confident set AFTER an ``aggregate`` — it REPLACES the frame.

    ``aggregate`` emits EXACTLY ``group_by`` keys (kept as columns via
    ``as_index=False``) plus each ``aggregations[].as`` output name, and nothing
    else — every prior column is dropped. So the confident set is RESET to those
    columns. Each is interpreter-guaranteed: ``aggregate`` fail-closes if a group
    key or an aggregation field is absent, and ``as`` names are the literal output
    column names. A malformed aggregate (missing/empty ``aggregations``) would
    abort the run before acceptance, so contributing nothing for it is safe.
    """
    params = op.get("params", {}) or {}
    aggregations = params.get("aggregations")
    if not isinstance(aggregations, list) or not aggregations:
        # Aggregate with no valid aggregations fail-closes at runtime; we cannot
        # claim any surviving column, so the frame's guaranteed columns are empty.
        return {}
    result: dict[str, str] = {}
    for key in params.get("group_by", []) or []:
        if isinstance(key, str) and key:
            result[key] = _ANY_TYPE
    for spec in aggregations:
        if not isinstance(spec, dict):
            return {}  # malformed → runtime fail-close → claim nothing
        out_name = spec.get("as")
        if not (out_name and spec.get("field") and spec.get("func")):
            return {}  # malformed aggregation → runtime fail-close → claim nothing
        result[out_name] = _ANY_TYPE
    return result


def infer_output_schema(operations: list[dict]) -> dict[str, str]:
    """Conservatively infer ``{column: type}`` the interpreter GUARANTEES on output.

    Threads each op in declared order through a running ``confident`` set so a cast
    on a column that is later renamed lands on its FINAL name, an aggregate resets
    the set to its produced columns, and a terminal report narrows + contributes
    its declared columns. The result is a safe LOWER BOUND — exactly the columns
    the interpreter cannot drop without erroring (see module docstring for the
    per-op soundness argument). Never declares a passthrough / derived / un-pinned
    column, and never a ``fetch`` column (deferred — not guaranteed).
    """
    confident: dict[str, str] = {}
    for op in operations:
        kind = op.get("kind")
        if kind == "transform":
            _apply_transform(op, confident)
        elif kind == "merge":
            _apply_merge(op, confident)
        elif kind == "aggregate":
            confident = _apply_aggregate(op, confident)
        # fetch/detect/reconcile: no GUARANTEED output column to add (deferred).

    # Terminal column narrowing + contribution: a trailing ``report`` with an
    # explicit ``columns`` list constrains the output to EXACTLY those columns
    # (report fail-closes if one is absent, then selects ``data[columns]``). Any
    # prior confident column NOT kept does not survive — drop it. Each kept report
    # column IS guaranteed present in the artifact frame, so contribute any report
    # column not already confident (typed ``"any"`` — its dtype is unknown).
    if operations:
        last = operations[-1]
        if last.get("kind") == "report":
            kept = last.get("params", {}).get("columns")
            if kept:
                kept_set = {c for c in kept if isinstance(c, str) and c}
                confident = {c: t for c, t in confident.items() if c in kept_set}
                for col in kept_set:
                    confident.setdefault(col, _ANY_TYPE)
    return confident


def acceptance_from_operations(operations: list[dict], brs: list[str]) -> list[dict]:
    """Derive assertable acceptance criteria from operation params + cover BRs."""
    criteria: list[dict] = []
    # Machine-checkable invariants implied by a merge dedupe_key. A given key yields
    # exactly ONE no_nulls + ONE unique criterion regardless of how many ops/keys
    # repeat it — dedupe on `seen_keys` so a repeated dedupe_key (within an op, or
    # across two merge ops) never emits duplicate AC ids (the validator does not
    # flag duplicate acceptance ids, and a {id: passed} consumer would silently
    # collapse them, masking a result).
    seen_keys: set[str] = set()
    for op in operations:
        if op["kind"] == "merge":
            # Every dedupe key implies an invariant — cover ALL of them, not just
            # the first (a 2-key dedupe left its second key unasserted before).
            for key in op.get("params", {}).get("dedupe_key", []) or []:
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                criteria.append({"id": f"AC-nonnull-{key}", "kind": "no_nulls",
                                 "expect": f"expr: nulls({key}) == 0", "source_br": list(brs)})
                criteria.append({"id": f"AC-unique-{key}", "kind": "invariant",
                                 "expect": f"expr: max_count({key}) == 1"})
    # Output schema check is always cheap + meaningful.
    criteria.append({"id": "AC-schema", "kind": "output_schema",
                     "expect": "output matches declared schema"})
    # Ensure every claimed BR is covered (validator enforces this).
    covered = {br for c in criteria for br in c.get("source_br", [])}
    for br in brs:
        if br not in covered:
            criteria.append({"id": f"AC-{br}", "kind": "custom",
                             "expect": f"BR {br} satisfied (manual review)", "source_br": [br]})
    return criteria


__all__ = ["infer_output_schema", "acceptance_from_operations"]
